"""Small local intent baseline and citation-first policy retriever."""

import json
import re
from pathlib import Path

import numpy as np
from openai import OpenAIError
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[1]
ROWS = [json.loads(line) for line in (ROOT / "fixtures" / "intents.jsonl").read_text().splitlines()]


def intent_features():
    return TfidfVectorizer(ngram_range=(1, 2), strip_accents="unicode", sublinear_tf=True)


vectorizer = intent_features()
features = vectorizer.fit_transform([row["text"] for row in ROWS])
classifier = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=17)
classifier.fit(features, [row["label"] for row in ROWS])

_POLICY = (ROOT / "data" / "policy" / "refund.md").read_text(encoding="utf8")
PASSAGES = [
    {"id": match.group(1), "title": match.group(2).strip(), "text": match.group(3).strip()}
    for match in re.finditer(r"## (P-\d+) (.+?)\n(.*?)(?=\n## |\Z)", _POLICY, re.DOTALL)
]
_retriever = TfidfVectorizer(ngram_range=(1, 2), strip_accents="unicode", sublinear_tf=True)
_policy_matrix = _retriever.fit_transform([p["title"] + " " + p["text"] for p in PASSAGES])
THRESHOLD = 0.48
SIMILARITY_THRESHOLD = 0.08


def assist(message: str, *, offline=False):
    vector = vectorizer.transform([message])
    probabilities = classifier.predict_proba(vector)[0]
    best = int(probabilities.argmax())
    intent = str(classifier.classes_[best])
    confidence = float(probabilities[best])
    rule = rules_intent(message)
    if rule != "other" and confidence < THRESHOLD:
        intent = rule
    nearest_similarity = float((features @ vector.T).toarray().max())
    query = _retriever.transform([message])
    scores = (_policy_matrix @ query.T).toarray().ravel()
    retrieval_backend = "tfidf-local"
    try:
        from service import local_models
        from service.ai_provider import embedding_query, policy_embeddings

        local = local_models.enabled() and not offline
        if local:
            vectors = local_models.policy_vectors()
            query_vector = local_models.encode(message)
        else:
            vectors = None if offline else policy_embeddings()
            query_vector = embedding_query(message) if vectors else None
        if vectors and query_vector:
            matrix = np.asarray(vectors, dtype=float)
            q = np.asarray(query_vector, dtype=float)
            if (
                q.ndim != 1
                or matrix.shape != (len(PASSAGES), q.size)
                or not np.isfinite(matrix).all()
                or not np.isfinite(q).all()
                or not q.any()
                or not matrix.any(axis=1).all()
            ):
                raise ValueError("Invalid embeddings")
            semantic = (matrix @ q) / (np.linalg.norm(matrix, axis=1) * np.linalg.norm(q) + 1e-12)
            scores = 0.75 * scores + 0.25 * semantic
            retrieval_backend = "MiniLM + TF-IDF" if local else "OpenAI + TF-IDF"
    except (OpenAIError, OSError, ValueError, TypeError, IndexError):
        pass
    ranked = sorted(range(len(PASSAGES)), key=lambda i: (-scores[i], PASSAGES[i]["id"]))
    evidence = [
        {**PASSAGES[i], "score": round(float(scores[i]), 4)}
        for i in ranked[:2]
        if scores[i] >= 0.04
    ]
    if not evidence:
        fallback = next(p for p in PASSAGES if p["id"] == "P-06")
        evidence = [{**fallback, "score": 0.0}]
    return {
        "intent": intent
        if confidence >= THRESHOLD and nearest_similarity >= SIMILARITY_THRESHOLD
        else "needs_review",
        "predicted_intent": intent,
        "confidence": round(confidence, 4),
        "threshold": THRESHOLD,
        "needs_review": confidence < THRESHOLD
        or nearest_similarity < SIMILARITY_THRESHOLD
        or intent == "other",
        "human_review_required": True,
        "nearest_example_similarity": round(nearest_similarity, 4),
        "citations": evidence,
        "guidance": evidence[0]["text"],
        "model": "rules-tfidf-logistic-v2",
        "retrieval_backend": retrieval_backend,
        "policy_version": "synthetic-2026-01",
    }


def rules_intent(message: str):
    text = message.casefold()
    rules = {
        "refund_failed": ("failed", "unsuccessful", "rejected", "never went through"),
        "replacement": ("replacement", "second refund", "another refund", "partial replacement"),
        "bank_settlement": ("bank", "statement", "settled", "balance", "received"),
        "refund_status": ("status", "update", "when", "where", "progress"),
    }
    hits = [label for label, words in rules.items() if any(word in text for word in words)]
    return hits[0] if len(hits) == 1 else "other"
