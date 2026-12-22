ALTER TABLE membership ADD COLUMN active boolean NOT NULL DEFAULT true;
CREATE TABLE review_policy (
  tenant_id text PRIMARY KEY REFERENCES tenant, version text NOT NULL, guidance text NOT NULL
);
CREATE TABLE admin_history (
  tenant_id text REFERENCES tenant, id bigint GENERATED ALWAYS AS IDENTITY,
  actor text NOT NULL, action text NOT NULL, target text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(tenant_id,id)
);
ALTER TABLE review_policy ENABLE ROW LEVEL SECURITY;
ALTER TABLE admin_history ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_boundary ON review_policy USING(tenant_id=current_setting('rt.tenant',true));
CREATE POLICY tenant_boundary ON admin_history USING(tenant_id=current_setting('rt.tenant',true));
CREATE INDEX inbox_pending ON inbox(tenant_id,case_id) WHERE processed_at IS NULL;
