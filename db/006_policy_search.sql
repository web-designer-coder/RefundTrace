CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE policy_chunk
    ADD COLUMN terms tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english'::regconfig, coalesce(heading,'')), 'A') ||
        setweight(to_tsvector('english'::regconfig, body), 'B')
    ) STORED,
    ADD COLUMN embedding vector(384),
    ADD COLUMN embed_attempts smallint NOT NULL DEFAULT 0 CHECK (embed_attempts BETWEEN 0 AND 3),
    ADD COLUMN embed_after timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN embed_lease text;

CREATE INDEX policy_chunk_terms ON policy_chunk USING gin(terms);
CREATE INDEX policy_chunk_embedding_queue ON policy_chunk(tenant_id,embed_after)
    WHERE embedding IS NULL AND embed_attempts<3;
