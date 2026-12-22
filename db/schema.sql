-- Phase 1 design for an empty PostgreSQL database. Validate before migration.
BEGIN;
CREATE TABLE tenant (id text PRIMARY KEY);
CREATE TABLE membership (
    tenant_id text REFERENCES tenant, actor_id text,
    role text NOT NULL CHECK (role IN ('reviewer','approver','admin')),
    PRIMARY KEY (tenant_id,actor_id)
);
CREATE TABLE merchant_order (
    tenant_id text REFERENCES tenant, id text, account_id text NOT NULL,
    PRIMARY KEY (tenant_id,id)
);
CREATE TABLE ticket (
    tenant_id text, id text, order_id text NOT NULL, status text NOT NULL,
    PRIMARY KEY (tenant_id,id), UNIQUE (tenant_id,id,order_id),
    FOREIGN KEY (tenant_id,order_id) REFERENCES merchant_order
);
CREATE TABLE message (
    tenant_id text, id text, ticket_id text NOT NULL, sent_at timestamptz NOT NULL,
    speaker text NOT NULL CHECK (speaker IN ('support','customer')),
    body text NOT NULL, PRIMARY KEY (tenant_id,id),
    FOREIGN KEY (tenant_id,ticket_id) REFERENCES ticket
);
CREATE TABLE obligation (
    tenant_id text, id text, order_id text NOT NULL,
    amount_minor bigint NOT NULL CHECK (amount_minor>0),
    currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    PRIMARY KEY (tenant_id,id), UNIQUE (tenant_id,id,order_id),
    FOREIGN KEY (tenant_id,order_id) REFERENCES merchant_order
);
-- Amounts on attempts inherit the obligation currency. Reject mismatches on ingestion.
CREATE TABLE attempt (
    tenant_id text, id text, obligation_id text NOT NULL,
    connector text NOT NULL, provider_ref text NOT NULL,
    amount_minor bigint NOT NULL CHECK (amount_minor>0),
    state text NOT NULL CHECK (state IN ('pending','succeeded','failed','unknown')),
    PRIMARY KEY (tenant_id,id), UNIQUE (tenant_id,connector,provider_ref),
    FOREIGN KEY (tenant_id,obligation_id) REFERENCES obligation
);
CREATE TABLE inbox (
    tenant_id text REFERENCES tenant, connector text, event_id text,
    occurred_at timestamptz NOT NULL, received_at timestamptz NOT NULL DEFAULT now(),
    body jsonb NOT NULL, processed_at timestamptz,
    PRIMARY KEY (tenant_id,connector,event_id)
);
CREATE INDEX pending_events ON inbox(received_at) WHERE processed_at IS NULL;
CREATE TABLE investigation (
    tenant_id text, id text, ticket_id text NOT NULL, obligation_id text NOT NULL,
    order_id text NOT NULL, revision integer NOT NULL DEFAULT 1 CHECK (revision>0),
    state text NOT NULL DEFAULT 'investigating' CHECK (state IN
      ('investigating','review','hold','superseded','escalated','approved','dispatching','unknown','linked')),
    assignee text, draft text, PRIMARY KEY (tenant_id,id),
    UNIQUE (tenant_id,ticket_id,obligation_id), UNIQUE (tenant_id,id,ticket_id),
    FOREIGN KEY (tenant_id,ticket_id,order_id) REFERENCES ticket(tenant_id,id,order_id),
    FOREIGN KEY (tenant_id,obligation_id,order_id) REFERENCES obligation(tenant_id,id,order_id),
    FOREIGN KEY (tenant_id,assignee) REFERENCES membership
);
CREATE INDEX review_queue ON investigation(tenant_id,state,assignee);
CREATE TABLE approval (
    tenant_id text, id text, case_id text NOT NULL, actor_id text NOT NULL,
    revision integer NOT NULL CHECK (revision>0), draft_digest text NOT NULL,
    policy_version text NOT NULL, target text NOT NULL,
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id,id), UNIQUE (tenant_id,case_id,revision),
    FOREIGN KEY (tenant_id,case_id,target) REFERENCES investigation(tenant_id,id,ticket_id),
    FOREIGN KEY (tenant_id,actor_id) REFERENCES membership
);
CREATE TABLE outbox (
    tenant_id text, approval_id text NOT NULL, action_key text,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN
      ('queued','sending','unknown','sent','cancelled','failed')),
    remote_id text, PRIMARY KEY (tenant_id,action_key), UNIQUE (tenant_id,approval_id),
    FOREIGN KEY (tenant_id,approval_id) REFERENCES approval
);
CREATE TABLE audit_entry (
    tenant_id text, id bigint GENERATED ALWAYS AS IDENTITY, case_id text NOT NULL,
    actor_ref text NOT NULL, action text NOT NULL, request_id text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (tenant_id,id),
    FOREIGN KEY (tenant_id,case_id) REFERENCES investigation
);
COMMIT;
