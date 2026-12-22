ALTER TABLE investigation_run ADD COLUMN telemetry jsonb NOT NULL DEFAULT '{}';
CREATE INDEX investigation_run_recent ON investigation_run(tenant_id,created_at DESC);
