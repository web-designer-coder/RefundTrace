CREATE TABLE investigation_run (
    tenant_id text NOT NULL,
    id text NOT NULL,
    case_id text NOT NULL,
    case_revision integer NOT NULL,
    policy_version text NOT NULL,
    actor_id text NOT NULL,
    prompt_version text NOT NULL,
    model text NOT NULL,
    model_revision text,
    outcome text NOT NULL CHECK (outcome IN ('ready','abstained')),
    stop_code text,
    trace jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id,id),
    FOREIGN KEY (tenant_id,case_id) REFERENCES investigation,
    FOREIGN KEY (tenant_id,actor_id) REFERENCES membership
);
CREATE INDEX investigation_run_case ON investigation_run(tenant_id,case_id,created_at DESC);

CREATE TABLE investigation_feedback (
    tenant_id text NOT NULL,
    run_id text NOT NULL,
    actor_id text NOT NULL,
    action text NOT NULL CHECK (action IN ('accept','edit','reject','escalate')),
    reason text NOT NULL CHECK (reason IN ('useful','wording','missing_evidence','incorrect','needs_review')),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id,run_id,actor_id,action,reason),
    FOREIGN KEY (tenant_id,run_id) REFERENCES investigation_run,
    FOREIGN KEY (tenant_id,actor_id) REFERENCES membership
);
ALTER TABLE investigation_run ENABLE ROW LEVEL SECURITY;
ALTER TABLE investigation_feedback ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_boundary ON investigation_run USING (tenant_id=current_setting('rt.tenant',true));
CREATE POLICY tenant_boundary ON investigation_feedback USING (tenant_id=current_setting('rt.tenant',true));
