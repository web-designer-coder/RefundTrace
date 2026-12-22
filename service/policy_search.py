"""Tenant-filtered policy retrieval and citation metadata."""

import json
import logging
import math
import os
import re
from collections import defaultdict
from contextlib import suppress
from uuid import uuid4

from service import local_models
from service.db import transaction

log = logging.getLogger("uvicorn.error")
DEFAULT_MODE = "lexical"
MODES = ("lexical", "vector", "hybrid", "bm25")
POOL_SIZE = 20
KEYS = ("document_id", "page_number", "position")
CHUNK_KEYS = ("tenant_id", *KEYS)
CHUNK_JOIN = """
    JOIN policy_chunk p ON (c.tenant_id,c.document_id,c.page_number,c.position)=
                            (p.tenant_id,p.document_id,p.page_number,p.position)
"""


def lock_corpus(conn, tenant, *, exclusive=False):
    statement = (
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))"
        if exclusive
        else "SELECT pg_advisory_xact_lock_shared(hashtextextended(%s,0))"
    )
    conn.execute(statement, (f"policy-corpus:{tenant}",))


def has_policy_history(conn, tenant):
    return (
        conn.execute(
            "SELECT 1 FROM policy_document WHERE tenant_id=%s AND publication<>'draft' LIMIT 1",
            (tenant,),
        ).fetchone()
        is not None
    )


def vector_value(values):
    if len(values) != 384 or not all(math.isfinite(v) for v in values) or not any(values):
        raise ValueError("Invalid MiniLM embedding")
    return json.dumps(values, allow_nan=False, separators=(",", ":"))


def lexical_candidates(conn, tenant, query):
    return conn.execute(
        """WITH search_query AS (
               SELECT string_agg(quote_literal(term),' | ' ORDER BY term)::tsquery AS words
               FROM unnest(tsvector_to_array(to_tsvector('english',%s))) AS term
           )
           SELECT c.*,ts_rank_cd(p.terms,q.words,32) AS score
           FROM current_policy_chunks c """
        + CHUNK_JOIN
        + """
           CROSS JOIN search_query q
           WHERE c.tenant_id=%s AND p.terms @@ q.words
           ORDER BY score DESC,c.document_key,c.page_number,c.position LIMIT %s""",
        (query, tenant, POOL_SIZE),
    ).fetchall()


def vector_candidates(conn, tenant, embedding):
    return conn.execute(
        """SELECT c.*,1-(p.embedding <=> %s::vector) AS score
           FROM current_policy_chunks c """
        + CHUNK_JOIN
        + """
           WHERE c.tenant_id=%s AND p.embedding IS NOT NULL
           ORDER BY score DESC,c.document_key,c.page_number,c.position LIMIT %s""",
        (embedding, tenant, POOL_SIZE),
    ).fetchall()


def bm25_candidates(conn, tenant, query):
    """Score active tenant chunks with Okapi BM25 (k1=1.2, b=0.75)."""
    return conn.execute(
        """WITH chunks AS MATERIALIZED (
               SELECT c.*,p.terms,(SELECT coalesce(sum(cardinality(t.positions)),0)
                   FROM unnest(p.terms) t) AS doc_length
               FROM current_policy_chunks c """
        + CHUNK_JOIN
        + """
               WHERE c.tenant_id=%s
           ), query AS (
               SELECT unnest(tsvector_to_array(to_tsvector('english',%s))) AS term
           ), corpus AS (
               SELECT count(*) AS documents, avg(doc_length)::float AS avg_length FROM chunks
           ), matches AS (
               SELECT c.document_id,c.page_number,c.position,q.term,c.doc_length,
                   cardinality(t.positions) AS tf
               FROM chunks c CROSS JOIN LATERAL unnest(c.terms) t
               JOIN query q ON q.term=t.lexeme
           ), frequency AS (
               SELECT term,count(*) AS df FROM matches GROUP BY term
           ), scores AS (
               SELECT document_id,page_number,position,
                   sum(ln(1 + (documents-df+0.5)/(df+0.5))
                       * (tf*2.2)/(tf + 1.2*(0.25 + 0.75*doc_length/nullif(avg_length,0))))
                   AS score
               FROM matches JOIN frequency USING (term) CROSS JOIN corpus
               GROUP BY document_id,page_number,position
           )
           SELECT c.*,s.score FROM chunks c JOIN scores s USING (document_id,page_number,position)
           ORDER BY score DESC,document_key,page_number,position LIMIT %s""",
        (tenant, query, POOL_SIZE),
    ).fetchall()


def chunk_key(row):
    return tuple(row[k] for k in KEYS)


def hybrid_candidates(lexical, semantic):
    by_key = {}
    scores = defaultdict(float)
    for candidates, weight in ((lexical, 0.65), (semantic, 0.35)):
        for rank, row in enumerate(candidates, 1):
            key = chunk_key(row)
            by_key[key] = row
            scores[key] += weight / (15 + rank)
    return [
        dict(by_key[key], score=value)
        for key, value in sorted(
            scores.items(),
            key=lambda item: (-item[1], by_key[item[0]]["document_key"], item[0]),
        )
    ]


def citation(row):
    return {
        "id": "policy:" + ":".join(str(x) for x in chunk_key(row)),
        "type": "policy_pdf",
        "title": row["title"],
        "text": row["body"],
        "score": round(float(row["score"]), 5),
        "document_id": row["document_id"],
        "version": row["version"],
        "page_number": row["page_number"],
        "heading": row["heading"],
        "effective_from": row["effective_from"].isoformat(),
        "document_key": row["document_key"],
    }


def search(conn, tenant, query, *, mode=None, embedding=None, limit=5):
    """Retrieve only eligible chunks. Vector and hybrid use local embeddings or lexical fallback."""
    mode = mode or os.getenv("POLICY_SEARCH_MODE", DEFAULT_MODE)
    mode = mode if mode in MODES else DEFAULT_MODE
    query = " ".join(query.split())[:1800]
    if not query:
        return [], mode
    if mode == "bm25":
        return [citation(row) for row in bm25_candidates(conn, tenant, query)[:limit]], mode
    if (
        mode != "lexical"
        and embedding is None
        and local_models.enabled()
        and conn.execute(
            """SELECT 1 FROM current_policy_chunks c """
            + CHUNK_JOIN
            + " WHERE c.tenant_id=%s AND p.embedding IS NOT NULL LIMIT 1",
            (tenant,),
        ).fetchone()
    ):
        with suppress(OSError, RuntimeError, TypeError, ValueError):
            embedding = vector_value(local_models.encode(query))
    lexical = lexical_candidates(conn, tenant, query) if mode != "vector" or not embedding else []
    if mode == "lexical" or not embedding:
        matches, backend = lexical, "lexical"
    else:
        semantic = [
            row for row in vector_candidates(conn, tenant, embedding) if row["score"] >= 0.30
        ]
        if mode == "vector":
            matches, backend = semantic, "vector"
        elif semantic:
            matches, backend = hybrid_candidates(lexical, semantic), "hybrid"
        else:
            matches, backend = lexical, "lexical"
    return [citation(row) for row in matches[:limit]], backend


def rewrite_for_case(message, record):
    """Expand the search only with verified workflow context."""
    if record["pending"] or not record["verified"]:
        context = "pending or unavailable provider evidence verify status"
    elif record["state"] == "superseded":
        context = "replacement covers obligation successful distinct attempts"
    elif record["state"] == "hold":
        context = "conflicting provider evidence pause and escalate"
    elif len(record["attempts"]) > 1:
        context = "partial replacement remaining amount compare attempts"
    else:
        context = "verify provider attempt before refund correction"
    return f"{message[:1500]}\n{context}"


def search_for_case(conn, tenant, message, record, *, mode=None):
    matches, backend = search(conn, tenant, message, mode=mode)
    if backend in ("lexical", "bm25") and matches:
        # Use payment facts to improve the ranking after a ticket term found policy evidence.
        # A rewrite alone must never turn a no-match case into a recommendation.
        matches, _ = search(conn, tenant, rewrite_for_case(message, record), mode=backend)
        return matches, f"{backend}-context"
    return matches, backend


def rerank_for_query(query, candidates):
    """Experimental heading and text coverage reranker for the development benchmark."""
    terms = set(re.findall(r"[a-z]{4,}", query.casefold()))
    if not terms:
        return candidates

    def score(item):
        index, row = item
        title_words = set(re.findall(r"[a-z]{4,}", (row["heading"] or "").casefold()))
        body_words = set(re.findall(r"[a-z]{4,}", row["text"].casefold()))
        return -(1 / (5 + index) + 0.15 * len(terms & title_words) + 0.02 * len(terms & body_words))

    return [row for _, row in sorted(enumerate(candidates), key=score)]


def index_batch(pool, tenant, size=8):
    """Lease chunks, embed outside the DB transaction, and commit only the owning result."""
    lease = uuid4().hex
    with transaction(pool, tenant) as conn:
        rows = conn.execute(
            """WITH jobs AS (
                   SELECT c.document_id,c.page_number,c.position,c.title,c.heading,c.body
                   FROM current_policy_chunks c """
            + CHUNK_JOIN
            + """
                   WHERE c.tenant_id=%s AND p.embedding IS NULL
                     AND p.embed_attempts<3 AND p.embed_after<=now()
                   ORDER BY p.embed_after,c.document_id,c.page_number,c.position
                   LIMIT %s FOR UPDATE OF p SKIP LOCKED
               )
               UPDATE policy_chunk p SET embed_lease=%s,embed_after=now()+interval '2 minutes',
                   embed_attempts=embed_attempts+1
               FROM jobs WHERE p.tenant_id=%s AND
                 (p.document_id,p.page_number,p.position)=(jobs.document_id,jobs.page_number,jobs.position)
               RETURNING jobs.*,p.embed_attempts""",
            (tenant, size, lease, tenant),
        ).fetchall()
    if not rows:
        return 0
    try:
        texts = [
            "\n".join(part for part in (row["title"], row["heading"], row["body"]) if part)
            for row in rows
        ]
        embeddings = [vector_value(vector) for vector in local_models.encode_batch(texts)]
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        log.warning("Policy embedding batch failed (%s)", type(error).__name__)
        embeddings = [None] * len(rows)
    with transaction(pool, tenant) as conn:
        for row, value in zip(rows, embeddings, strict=True):
            conn.execute(
                """UPDATE policy_chunk SET embedding=%s::vector,embed_lease=NULL,
                   embed_after=now()+%s*interval '1 second'
                   WHERE tenant_id=%s AND document_id=%s AND page_number=%s AND position=%s
                   AND embed_lease=%s""",
                (value, 2 ** row["embed_attempts"], tenant, *chunk_key(row), lease),
            )
    return len(rows)
