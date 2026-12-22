CREATE TABLE local_account (
  username text PRIMARY KEY, tenant_id text NOT NULL, actor_id text NOT NULL,
  password_hash text NOT NULL, enabled boolean NOT NULL DEFAULT true,
  UNIQUE(tenant_id,actor_id), FOREIGN KEY(tenant_id,actor_id) REFERENCES membership
);
CREATE TABLE app_session (
  token_hash text PRIMARY KEY, username text NOT NULL REFERENCES local_account,
  expires_at timestamptz NOT NULL
);
CREATE INDEX session_expiry ON app_session(expires_at);
CREATE TABLE login_limit (
  bucket text PRIMARY KEY, attempts integer NOT NULL, until_at timestamptz NOT NULL
);
ALTER TABLE attempt ADD COLUMN event_version bigint NOT NULL DEFAULT 0;
ALTER TABLE investigation
  ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN verified boolean NOT NULL DEFAULT true,
  ADD COLUMN provider_version bigint NOT NULL DEFAULT 0,
  ADD COLUMN remaining_minor bigint CHECK (remaining_minor >= 0),
  ADD COLUMN reason text NOT NULL DEFAULT '',
  ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();
-- One active investigation per obligation in the single-order pilot.
ALTER TABLE investigation ADD UNIQUE (tenant_id,obligation_id);
ALTER TABLE inbox
  ADD COLUMN case_id text NOT NULL,
  ADD COLUMN retries int NOT NULL DEFAULT 0,
  ADD COLUMN available_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN result text CHECK(result IN ('applied','stale','conflict','dead')),
  ADD FOREIGN KEY (tenant_id,case_id) REFERENCES investigation;
CREATE INDEX case_events ON inbox(tenant_id,case_id,received_at);
ALTER TABLE audit_entry ADD COLUMN detail jsonb NOT NULL DEFAULT '{}';
CREATE INDEX case_history ON audit_entry(tenant_id,case_id,id);
CREATE INDEX case_recent ON investigation(tenant_id,updated_at DESC,id);
ALTER TABLE approval ADD COLUMN request_key text NOT NULL, ADD UNIQUE (tenant_id,request_key);
CREATE TABLE case_note (
  tenant_id text, id bigint GENERATED ALWAYS AS IDENTITY, case_id text NOT NULL,
  actor_id text NOT NULL, body text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id,id), FOREIGN KEY (tenant_id,case_id) REFERENCES investigation,
  FOREIGN KEY (tenant_id,actor_id) REFERENCES membership
);
-- The service role does not own these tables and cannot bypass row policies.
DO $$
DECLARE tbl text;
BEGIN
  FOREACH tbl IN ARRAY ARRAY['tenant','membership','merchant_order','ticket','message',
    'obligation','attempt','inbox','investigation','approval','outbox','audit_entry','case_note']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',tbl);
    EXECUTE format('CREATE POLICY tenant_boundary ON %I USING (%I = current_setting(''rt.tenant'',true))',
        tbl, CASE WHEN tbl='tenant' THEN 'id' ELSE 'tenant_id' END);
  END LOOP;
END $$;

