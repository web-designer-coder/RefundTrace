ALTER TABLE inbox
    ADD COLUMN failure_code text,
    ADD COLUMN quarantine_revision int,
    ADD COLUMN replay_count int NOT NULL DEFAULT 0 CHECK (replay_count >= 0);

CREATE TABLE connector_event_replay (
    tenant_id text NOT NULL,
    connector text NOT NULL,
    event_id text NOT NULL,
    replay_key text NOT NULL,
    replay_number int NOT NULL CHECK (replay_number > 0),
    PRIMARY KEY (tenant_id,connector,event_id,replay_key),
    FOREIGN KEY (tenant_id,connector,event_id) REFERENCES inbox
);
ALTER TABLE connector_event_replay ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_boundary ON connector_event_replay
    USING (tenant_id=current_setting('rt.tenant',true));

CREATE INDEX connector_event_recent ON inbox(tenant_id,received_at DESC);
