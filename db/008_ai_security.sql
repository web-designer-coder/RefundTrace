CREATE TABLE ai_rate_bucket (
    tenant_id text NOT NULL REFERENCES tenant,
    action text NOT NULL CHECK (action IN ('upload','investigate')),
    bucket text NOT NULL,
    window_start timestamptz NOT NULL,
    requests integer NOT NULL CHECK (requests > 0),
    PRIMARY KEY (tenant_id,action,bucket,window_start)
);
ALTER TABLE ai_rate_bucket ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_boundary ON ai_rate_bucket USING (tenant_id=current_setting('rt.tenant',true));

CREATE TABLE security_event (
    tenant_id text NOT NULL REFERENCES tenant,
    key text NOT NULL,
    category text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id,key)
);
ALTER TABLE security_event ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_boundary ON security_event USING (tenant_id=current_setting('rt.tenant',true));

ALTER TABLE investigation ADD COLUMN draft_policy_version text;
ALTER TABLE policy_document
    ADD COLUMN security_review text NOT NULL DEFAULT 'pending'
        CHECK (security_review IN ('pending','clear','restricted')),
    ADD COLUMN security_pages integer[] NOT NULL DEFAULT '{}',
    ADD COLUMN security_reason text;

-- Determine the winning version first. A blocked version must not revive its predecessor.
CREATE OR REPLACE VIEW current_policy_documents WITH (security_invoker=true) AS
SELECT tenant_id,id,document_key,title,version,effective_from
FROM (
    SELECT DISTINCT ON (tenant_id,document_key)
        tenant_id,id,document_key,title,version,effective_from,publication,security_review
    FROM policy_document
    WHERE effective_from <= (now() AT TIME ZONE 'UTC')::date
      AND (publication='published' OR
           (publication='retired' AND (retired_at AT TIME ZONE 'UTC')::date >= effective_from))
    ORDER BY tenant_id,document_key,effective_from DESC,version DESC
) timeline
WHERE publication='published' AND security_review='clear';
