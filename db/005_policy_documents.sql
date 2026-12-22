CREATE TABLE policy_document (
    tenant_id text NOT NULL REFERENCES tenant,
    id text NOT NULL,
    document_key text NOT NULL,
    title text NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    effective_from date NOT NULL,
    sha256 text NOT NULL,
    pdf bytea NOT NULL CHECK (octet_length(pdf) BETWEEN 1 AND 4194304),
    uploaded_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    publication text NOT NULL DEFAULT 'draft' CHECK (publication IN ('draft','published','retired')),
    published_at timestamptz,
    retired_at timestamptz,
    ingestion text NOT NULL DEFAULT 'queued'
        CHECK (ingestion IN ('queued','processing','ready','needs_review','failed')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_token text,
    lease_until timestamptz,
    failure text,
    page_count integer NOT NULL DEFAULT 0,
    unreadable_pages integer[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (tenant_id,id),
    UNIQUE (tenant_id,document_key,version),
    UNIQUE (tenant_id,document_key,effective_from,sha256),
    FOREIGN KEY (tenant_id,uploaded_by) REFERENCES membership,
    CHECK ((ingestion='processing') = (lease_token IS NOT NULL AND lease_until IS NOT NULL)),
    CHECK (publication='draft' OR (ingestion='ready' AND published_at IS NOT NULL)),
    CHECK ((publication='retired') = (retired_at IS NOT NULL))
);

CREATE TABLE policy_page (
    tenant_id text NOT NULL,
    document_id text NOT NULL,
    page_number integer NOT NULL CHECK (page_number > 0),
    extracted_text text NOT NULL,
    readable boolean NOT NULL,
    PRIMARY KEY (tenant_id,document_id,page_number),
    FOREIGN KEY (tenant_id,document_id) REFERENCES policy_document
);

CREATE TABLE policy_chunk (
    tenant_id text NOT NULL,
    document_id text NOT NULL,
    page_number integer NOT NULL,
    position integer NOT NULL CHECK (position > 0),
    heading text,
    body text NOT NULL CHECK (length(body) BETWEEN 1 AND 1200),
    PRIMARY KEY (tenant_id,document_id,page_number,position),
    FOREIGN KEY (tenant_id,document_id,page_number) REFERENCES policy_page
);

ALTER TABLE policy_document ENABLE ROW LEVEL SECURITY;
ALTER TABLE policy_page ENABLE ROW LEVEL SECURITY;
ALTER TABLE policy_chunk ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_boundary ON policy_document USING (tenant_id=current_setting('rt.tenant',true));
CREATE POLICY tenant_boundary ON policy_page USING (tenant_id=current_setting('rt.tenant',true));
CREATE POLICY tenant_boundary ON policy_chunk USING (tenant_id=current_setting('rt.tenant',true));
CREATE INDEX policy_ingestion_queue
    ON policy_document(tenant_id,available_at,created_at) WHERE ingestion IN ('queued','processing');
CREATE INDEX policy_version_timeline
    ON policy_document(tenant_id,document_key,effective_from DESC,version DESC)
    WHERE publication IN ('published','retired');

-- An applicable retirement ends the policy timeline. A canceled future version never starts it.
CREATE VIEW current_policy_documents WITH (security_invoker=true) AS
SELECT tenant_id,id,document_key,title,version,effective_from
FROM (
    SELECT DISTINCT ON (tenant_id,document_key)
        tenant_id,id,document_key,title,version,effective_from,publication
    FROM policy_document
    WHERE effective_from <= (now() AT TIME ZONE 'UTC')::date
      AND (publication='published' OR
           (publication='retired' AND (retired_at AT TIME ZONE 'UTC')::date >= effective_from))
    ORDER BY tenant_id,document_key,effective_from DESC,version DESC
) timeline
WHERE publication='published';

CREATE VIEW current_policy_chunks WITH (security_invoker=true) AS
SELECT d.tenant_id,d.id AS document_id,d.document_key,d.title,d.version,d.effective_from,
       c.page_number,c.position,c.heading,c.body
FROM current_policy_documents d
JOIN policy_chunk c ON (c.tenant_id,c.document_id)=(d.tenant_id,d.id);
