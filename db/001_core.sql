-- Kestrel control database, PostgreSQL 17. Apply once with the migration owner.
-- Independent of the read-only enterprise warehouse and Superset metadata database.
BEGIN;
CREATE SCHEMA kestrel;
REVOKE ALL ON SCHEMA kestrel FROM PUBLIC;
SET LOCAL search_path = kestrel, pg_catalog;

CREATE TABLE principals (
    tenant_id uuid NOT NULL,
    principal_id uuid NOT NULL,
    issuer text NOT NULL,
    subject text NOT NULL,
    disabled_at timestamptz,
    PRIMARY KEY (tenant_id, principal_id),
    UNIQUE (tenant_id, issuer, subject)
);

CREATE TABLE threads (
    tenant_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    title text NOT NULL CHECK (length(title) <= 200 AND title ~ '[^[:space:]]'),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    archived_at timestamptz,
    PRIMARY KEY (tenant_id, thread_id),
    FOREIGN KEY (tenant_id, owner_id) REFERENCES principals
);
CREATE INDEX threads_inbox ON threads (tenant_id, owner_id, created_at DESC, thread_id DESC)
    WHERE archived_at IS NULL;

-- Forks can use an earlier state from a different branch of this same thread.
CREATE TABLE branches (
    tenant_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    version bigint NOT NULL DEFAULT 0 CHECK (version BETWEEN 0 AND 9007199254740991),
    is_root boolean NOT NULL DEFAULT false,
    fork_state_id uuid,
    head_state_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, branch_id),
    UNIQUE (tenant_id, thread_id, branch_id),
    FOREIGN KEY (tenant_id, thread_id) REFERENCES threads,
    CHECK (NOT is_root OR fork_state_id IS NULL),
    CHECK (CASE WHEN version = 0 THEN head_state_id IS NOT DISTINCT FROM fork_state_id
                ELSE head_state_id IS NOT NULL END)
);
CREATE UNIQUE INDEX one_root_per_thread ON branches (tenant_id, thread_id) WHERE is_root;
CREATE INDEX branches_history ON branches (tenant_id, thread_id, created_at, branch_id);

CREATE TABLE idempotency (
    tenant_id uuid NOT NULL,
    principal_id uuid NOT NULL,
    action text NOT NULL,
    request_key uuid NOT NULL,
    request_digest text NOT NULL CHECK (length(request_digest) > 0),
    -- A compact receipt, including stable client-facing IDs, never a cached data page.
    receipt jsonb NOT NULL CHECK (jsonb_typeof(receipt) = 'object'),
    http_status smallint NOT NULL CHECK (http_status BETWEEN 200 AND 299),
    created_at timestamptz NOT NULL DEFAULT now(),
    retain_until timestamptz,
    PRIMARY KEY (tenant_id, principal_id, action, request_key),
    FOREIGN KEY (tenant_id, principal_id) REFERENCES principals
);
CREATE INDEX idempotency_gc ON idempotency (tenant_id, retain_until) WHERE retain_until IS NOT NULL;
CREATE INDEX idempotency_open_receipts ON idempotency (tenant_id, (receipt ->> 'turn_id'))
    WHERE retain_until IS NULL;

CREATE TABLE catalogue_releases (
    tenant_id uuid NOT NULL,
    catalogue_id uuid NOT NULL,
    domain text NOT NULL,
    source_revision text NOT NULL,
    encoder_revision text,
    status text NOT NULL CHECK (status IN ('building','active','retired','revoked')),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, catalogue_id)
);
CREATE UNIQUE INDEX one_active_catalogue ON catalogue_releases (tenant_id, domain) WHERE status = 'active';

CREATE TABLE catalogue_items (
    tenant_id uuid NOT NULL,
    catalogue_id uuid NOT NULL,
    item_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('dataset','column','dimension','metric','example','passage')),
    item_key text NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    description text NOT NULL,
    definition jsonb NOT NULL CHECK (jsonb_typeof(definition) = 'object'),
    access_key text NOT NULL,
    revoked_at timestamptz,
    terms tsvector GENERATED ALWAYS AS
        (to_tsvector('simple'::regconfig, item_key || ' ' || description)) STORED,
    PRIMARY KEY (tenant_id, catalogue_id, item_id),
    UNIQUE (tenant_id, catalogue_id, kind, item_key),
    FOREIGN KEY (tenant_id, catalogue_id) REFERENCES catalogue_releases
);
CREATE INDEX catalogue_lexical ON catalogue_items USING gin (terms) WHERE revoked_at IS NULL;

CREATE TABLE catalogue_links (
    tenant_id uuid NOT NULL,
    catalogue_id uuid NOT NULL,
    source_id uuid NOT NULL,
    target_id uuid NOT NULL,
    relation text NOT NULL CHECK (relation IN ('requires','contains','approved_join','lineage')),
    rule jsonb NOT NULL CHECK (jsonb_typeof(rule) = 'object'),
    PRIMARY KEY (tenant_id, catalogue_id, source_id, target_id, relation),
    FOREIGN KEY (tenant_id, catalogue_id, source_id) REFERENCES catalogue_items,
    FOREIGN KEY (tenant_id, catalogue_id, target_id) REFERENCES catalogue_items,
    CHECK (source_id <> target_id)
);
CREATE INDEX catalogue_reverse ON catalogue_links (tenant_id, catalogue_id, target_id);

CREATE TYPE turn_status AS ENUM
    ('queued','running','needs_input','reconciling','succeeded','failed','cancelled','denied','expired');

CREATE TABLE turns (
    tenant_id uuid NOT NULL,
    turn_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    expected_version bigint NOT NULL CHECK (expected_version BETWEEN 0 AND 9007199254740991),
    input_text text NOT NULL CHECK (length(input_text) <= 8000 AND input_text ~ '[^[:space:]]'),
    referenced_result_id uuid,
    dashboard_id uuid,
    base_revision integer CHECK (base_revision >= 1),
    release_id uuid NOT NULL,
    catalogue_id uuid,
    status turn_status NOT NULL DEFAULT 'queued',
    stage text NOT NULL DEFAULT 'accepted' CHECK (stage ~ '^[a-z][a-z0-9_]{0,63}$'),
    checkpoint jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(checkpoint) = 'object'),
    lease_token uuid,
    lease_until timestamptz,
    deadline_at timestamptz,
    attempt integer NOT NULL DEFAULT 0 CHECK (attempt >= 0),
    event_seq bigint NOT NULL DEFAULT 0 CHECK (event_seq BETWEEN 0 AND 9007199254740991),
    answer text CHECK (length(answer) BETWEEN 1 AND 32000),
    reason_code text,
    created_at timestamptz NOT NULL DEFAULT now(),
    cancel_requested_at timestamptz,
    finished_at timestamptz,
    PRIMARY KEY (tenant_id, turn_id),
    UNIQUE (tenant_id, thread_id, turn_id),
    UNIQUE (tenant_id, branch_id, turn_id),
    FOREIGN KEY (tenant_id, thread_id, branch_id) REFERENCES branches (tenant_id, thread_id, branch_id),
    FOREIGN KEY (tenant_id, catalogue_id) REFERENCES catalogue_releases,
    CHECK (base_revision IS NULL OR dashboard_id IS NOT NULL),
    CHECK ((lease_token IS NULL) = (lease_until IS NULL)),
    CHECK (lease_token IS NULL OR status IN ('running','reconciling')),
    CHECK (status <> 'running' OR lease_token IS NOT NULL),
    CHECK (status <> 'succeeded' OR answer IS NOT NULL),
    CHECK ((finished_at IS NOT NULL) = (status IN ('succeeded','failed','cancelled','denied','expired')))
);
CREATE UNIQUE INDEX one_open_turn ON turns (tenant_id, branch_id)
    WHERE status IN ('queued','running','needs_input','reconciling');
CREATE INDEX turns_history ON turns (tenant_id, branch_id, created_at, turn_id);
CREATE INDEX turns_ready ON turns (tenant_id, created_at, turn_id) WHERE status = 'queued';
CREATE INDEX turns_recovery ON turns (tenant_id, lease_until)
    WHERE status IN ('running','reconciling');

CREATE TABLE turn_events (
    tenant_id uuid NOT NULL,
    turn_id uuid NOT NULL,
    event_id bigint NOT NULL CHECK (event_id BETWEEN 1 AND 9007199254740991),
    status turn_status NOT NULL,
    stage text NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(payload) = 'object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id, turn_id, event_id),
    FOREIGN KEY (tenant_id, turn_id) REFERENCES turns
);

CREATE TABLE clarifications (
    tenant_id uuid NOT NULL,
    clarification_id uuid NOT NULL,
    turn_id uuid NOT NULL,
    question text NOT NULL CHECK (length(question) <= 8000 AND question ~ '[^[:space:]]'),
    proposal jsonb NOT NULL CHECK (jsonb_typeof(proposal) = 'object'),
    reply text CHECK (length(reply) <= 8000 AND reply ~ '[^[:space:]]'),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    answered_at timestamptz,
    PRIMARY KEY (tenant_id, clarification_id),
    FOREIGN KEY (tenant_id, turn_id) REFERENCES turns,
    CHECK ((reply IS NULL) = (answered_at IS NULL)),
    CHECK (expires_at > created_at AND (answered_at IS NULL OR answered_at < expires_at))
);
CREATE UNIQUE INDEX one_open_question ON clarifications (tenant_id, turn_id) WHERE answered_at IS NULL;

-- One durable row per logical external effect, including each chart.
CREATE TABLE operations (
    tenant_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    turn_id uuid NOT NULL,
    step_key text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('query','cohort','chart','dashboard')),
    status text NOT NULL CHECK (status IN ('reserved','dispatching','unknown','succeeded','failed','cancelled')),
    input_digest text NOT NULL,
    external_ref text,
    metadata jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(metadata) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, operation_id),
    UNIQUE (tenant_id, turn_id, step_key),
    UNIQUE (tenant_id, thread_id, operation_id),
    FOREIGN KEY (tenant_id, thread_id, turn_id) REFERENCES turns (tenant_id, thread_id, turn_id),
    CHECK (status <> 'succeeded' OR external_ref IS NOT NULL)
);
CREATE INDEX operations_pending ON operations (tenant_id, updated_at)
    WHERE status IN ('reserved','dispatching','unknown');

CREATE TABLE results (
    tenant_id uuid NOT NULL,
    result_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    snapshot_ref text NOT NULL,
    data_ref text NOT NULL,
    scope_ref text NOT NULL,
    manifest jsonb NOT NULL CHECK (jsonb_typeof(manifest) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    PRIMARY KEY (tenant_id, result_id),
    UNIQUE (tenant_id, thread_id, result_id),
    UNIQUE (tenant_id, operation_id),
    FOREIGN KEY (tenant_id, thread_id, operation_id) REFERENCES operations (tenant_id, thread_id, operation_id),
    CHECK (expires_at > created_at)
);
CREATE INDEX results_expiry ON results (tenant_id, expires_at) WHERE revoked_at IS NULL;
ALTER TABLE turns ADD FOREIGN KEY (tenant_id, thread_id, referenced_result_id)
    REFERENCES results (tenant_id, thread_id, result_id);

CREATE TABLE analysis_states (
    tenant_id uuid NOT NULL,
    state_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    turn_id uuid NOT NULL,
    parent_state_id uuid,
    result_id uuid,
    cohort_result_id uuid,
    schema_version integer NOT NULL CHECK (schema_version > 0),
    state jsonb NOT NULL CHECK (jsonb_typeof(state) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, state_id),
    UNIQUE (tenant_id, thread_id, state_id),
    UNIQUE (tenant_id, turn_id),
    FOREIGN KEY (tenant_id, thread_id, turn_id) REFERENCES turns (tenant_id, thread_id, turn_id),
    FOREIGN KEY (tenant_id, thread_id, parent_state_id) REFERENCES analysis_states (tenant_id, thread_id, state_id),
    FOREIGN KEY (tenant_id, thread_id, result_id) REFERENCES results (tenant_id, thread_id, result_id),
    FOREIGN KEY (tenant_id, thread_id, cohort_result_id) REFERENCES results (tenant_id, thread_id, result_id),
    CHECK (parent_state_id IS DISTINCT FROM state_id)
);
ALTER TABLE branches ADD FOREIGN KEY (tenant_id, thread_id, head_state_id)
    REFERENCES analysis_states (tenant_id, thread_id, state_id);
ALTER TABLE branches ADD FOREIGN KEY (tenant_id, thread_id, fork_state_id)
    REFERENCES analysis_states (tenant_id, thread_id, state_id);

CREATE TABLE summaries (
    tenant_id uuid NOT NULL,
    summary_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    through_turn_id uuid NOT NULL,
    source_turn_ids uuid[] NOT NULL CHECK (cardinality(source_turn_ids) > 0),
    body text NOT NULL,
    omissions text[] NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, summary_id),
    FOREIGN KEY (tenant_id, branch_id, through_turn_id) REFERENCES turns (tenant_id, branch_id, turn_id)
);
CREATE INDEX summaries_latest ON summaries (tenant_id, branch_id, created_at DESC);

CREATE TABLE dashboards (
    tenant_id uuid NOT NULL,
    dashboard_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    native_id text,
    revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
    native_version text,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, dashboard_id),
    UNIQUE (tenant_id, thread_id, dashboard_id),
    UNIQUE (tenant_id, native_id),
    FOREIGN KEY (tenant_id, thread_id) REFERENCES threads,
    CHECK (revision = 0 OR (native_id IS NOT NULL AND native_version IS NOT NULL))
);
ALTER TABLE turns ADD FOREIGN KEY (tenant_id, thread_id, dashboard_id)
    REFERENCES dashboards (tenant_id, thread_id, dashboard_id);

CREATE TABLE dashboard_revisions (
    tenant_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    dashboard_id uuid NOT NULL,
    revision integer NOT NULL CHECK (revision >= 1),
    operation_id uuid NOT NULL,
    result_id uuid NOT NULL,
    spec jsonb NOT NULL CHECK (jsonb_typeof(spec) = 'object'),
    chart_map jsonb NOT NULL CHECK (jsonb_typeof(chart_map) = 'object'),
    native_id text NOT NULL,
    native_version text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, dashboard_id, revision),
    UNIQUE (tenant_id, operation_id),
    UNIQUE (tenant_id, native_id),
    FOREIGN KEY (tenant_id, thread_id, dashboard_id) REFERENCES dashboards (tenant_id, thread_id, dashboard_id),
    FOREIGN KEY (tenant_id, thread_id, operation_id) REFERENCES operations (tenant_id, thread_id, operation_id),
    FOREIGN KEY (tenant_id, thread_id, result_id) REFERENCES results (tenant_id, thread_id, result_id)
);

CREATE TABLE feedback (
    tenant_id uuid NOT NULL,
    feedback_id uuid NOT NULL,
    turn_id uuid NOT NULL,
    category text NOT NULL CHECK (category IN ('wrong_source','wrong_filter','wrong_value','wrong_chart','other')),
    comment text CHECK (length(comment) <= 2000 AND comment ~ '[^[:space:]]'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, feedback_id),
    FOREIGN KEY (tenant_id, turn_id) REFERENCES turns
);
CREATE INDEX feedback_turn ON feedback (tenant_id, turn_id);

CREATE TABLE audit (
    tenant_id uuid NOT NULL,
    audit_id uuid NOT NULL,
    principal_id uuid NOT NULL,
    turn_id uuid,
    action text NOT NULL,
    decision text NOT NULL,
    policy_revision text NOT NULL,
    trace_ref text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id, audit_id),
    FOREIGN KEY (tenant_id, principal_id) REFERENCES principals,
    FOREIGN KEY (tenant_id, turn_id) REFERENCES turns
);
CREATE INDEX audit_by_time ON audit (tenant_id, created_at);


-- Concurrent branches can point to the same dashboard. Serialize assistant edits.
CREATE UNIQUE INDEX one_open_dashboard_edit ON turns (tenant_id, dashboard_id)
    WHERE base_revision IS NOT NULL AND status IN ('queued','running','needs_input','reconciling');

CREATE FUNCTION guard_turn() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, kestrel AS $$
DECLARE
    active_at timestamptz;
    remaining_ms bigint;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'queued' THEN
            RAISE EXCEPTION 'initial status must be queued' USING ERRCODE = '23514';
        END IF;
        PERFORM 1 FROM branches
          WHERE tenant_id = NEW.tenant_id AND thread_id = NEW.thread_id
            AND branch_id = NEW.branch_id AND version = NEW.expected_version FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'unknown branch or stale version' USING ERRCODE = 'K0001';
        END IF;
        RETURN NEW;
    END IF;

    IF OLD.status = NEW.status THEN RETURN NEW; END IF;
    IF NOT (CASE OLD.status
        WHEN 'queued' THEN NEW.status IN ('running','cancelled','failed','denied','expired')
        WHEN 'running' THEN NEW.status IN ('queued','needs_input','reconciling','succeeded','cancelled','failed','denied','expired')
        WHEN 'needs_input' THEN NEW.status IN ('queued','cancelled','denied','expired','failed')
        WHEN 'reconciling' THEN NEW.status IN ('running','queued','succeeded','failed','denied','cancelled','expired')
        ELSE false END) THEN
        RAISE EXCEPTION 'invalid turn transition: % to %', OLD.status, NEW.status USING ERRCODE = '23514';
    END IF;
    IF NEW.status IN ('queued','needs_input','succeeded','failed','denied','cancelled','expired')
        AND EXISTS (SELECT 1 FROM operations WHERE tenant_id = OLD.tenant_id AND turn_id = OLD.turn_id
                                      AND status IN ('reserved','dispatching','unknown')) THEN
        RAISE EXCEPTION 'reconcile unfinished external actions first' USING ERRCODE = 'K0003';
    END IF;
    IF NEW.status IN ('queued','needs_input') AND NEW.cancel_requested_at IS NOT NULL THEN
        RAISE EXCEPTION 'a cancelled turn cannot wait or requeue' USING ERRCODE = 'K0004';
    END IF;
    -- User wait consumes no active compute budget. Only a newly resumed
    -- clarification creates a relative deadline. Recovery retains the old one.
    IF NEW.status = 'needs_input' THEN
        active_at := clock_timestamp();
        remaining_ms := floor(extract(epoch FROM OLD.deadline_at - active_at) * 1000);
        IF remaining_ms IS NULL OR remaining_ms <= 0 OR OLD.lease_until <= active_at THEN
            RAISE EXCEPTION 'cannot pause expired work' USING ERRCODE = 'K0004';
        END IF;
        NEW.deadline_at := NULL;
        NEW.checkpoint := (NEW.checkpoint - 'deadline_utc') || jsonb_build_object('remaining_ms',remaining_ms);
    ELSIF OLD.status = 'needs_input' AND NEW.status = 'queued' THEN
        NEW.deadline_at := NULL;
        NEW.checkpoint := (NEW.checkpoint - 'deadline_utc') ||
                          jsonb_build_object('remaining_ms',OLD.checkpoint->'remaining_ms');
    ELSIF OLD.status = 'queued' AND NEW.status = 'running' THEN
        IF OLD.checkpoint ? 'remaining_ms' THEN
            remaining_ms := (OLD.checkpoint->>'remaining_ms')::bigint;
            IF remaining_ms IS NULL OR remaining_ms <= 0 THEN
                RAISE EXCEPTION 'no active budget to resume' USING ERRCODE = 'K0004';
            END IF;
            NEW.deadline_at := clock_timestamp() + remaining_ms * interval '1 millisecond';
        ELSIF OLD.deadline_at IS NOT NULL THEN
            NEW.deadline_at := OLD.deadline_at;
        END IF;
        NEW.checkpoint := (NEW.checkpoint - 'remaining_ms') || jsonb_build_object('deadline_utc',NEW.deadline_at);
    ELSIF NEW.status = 'queued' THEN
        NEW.deadline_at := OLD.deadline_at;
        NEW.checkpoint := NEW.checkpoint - 'remaining_ms';
    END IF;
    IF NEW.status = 'succeeded' THEN
        UPDATE branches b
            SET version = b.version + 1, head_state_id = s.state_id
            FROM analysis_states s
            WHERE b.tenant_id = OLD.tenant_id AND b.branch_id = OLD.branch_id
              AND b.version = OLD.expected_version
              AND s.tenant_id = OLD.tenant_id AND s.turn_id = OLD.turn_id
              AND s.parent_state_id IS NOT DISTINCT FROM b.head_state_id
              AND OLD.cancel_requested_at IS NULL
              AND OLD.lease_until > clock_timestamp();
        IF NOT FOUND THEN
            RAISE EXCEPTION 'success requires valid lease, parent and version' USING ERRCODE = 'K0001';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_turn BEFORE INSERT OR UPDATE OF status ON turns
    FOR EACH ROW EXECUTE FUNCTION guard_turn();

-- The worker sets its own lease token with set_config(..., true) in each short
-- transaction. Never copy a token read by a late callback from a newer lease.
CREATE FUNCTION guard_operation() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, kestrel AS $$
DECLARE
    entry turns%ROWTYPE;
    worker_token uuid := nullif(current_setting('kestrel.lease_token', true), '')::uuid;
BEGIN
    SELECT * INTO entry FROM turns
      WHERE tenant_id = NEW.tenant_id AND turn_id = NEW.turn_id
        AND status IN ('running','reconciling') AND lease_token = worker_token FOR UPDATE;
    IF NOT FOUND OR entry.lease_until <= clock_timestamp() THEN
        RAISE EXCEPTION 'operation requires a current worker lease' USING ERRCODE = 'K0002';
    END IF;
    IF NEW.status IN ('reserved','dispatching')
        AND (entry.status <> 'running' OR entry.cancel_requested_at IS NOT NULL
             OR entry.deadline_at IS NULL OR entry.deadline_at <= clock_timestamp()) THEN
        RAISE EXCEPTION 'new effects blocked by cancellation, phase or deadline' USING ERRCODE = 'K0004';
    END IF;
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'reserved' THEN
            RAISE EXCEPTION 'an effect must be reserved first' USING ERRCODE = '23514';
        END IF;
    ELSE
        IF (OLD.tenant_id, OLD.operation_id, OLD.thread_id, OLD.turn_id, OLD.step_key, OLD.kind, OLD.input_digest)
            IS DISTINCT FROM
           (NEW.tenant_id, NEW.operation_id, NEW.thread_id, NEW.turn_id, NEW.step_key, NEW.kind, NEW.input_digest)
            OR NOT (CASE OLD.status
                WHEN 'reserved' THEN NEW.status IN ('dispatching','failed','cancelled')
                WHEN 'dispatching' THEN NEW.status IN ('unknown','succeeded','failed','cancelled')
                WHEN 'unknown' THEN NEW.status IN ('unknown','succeeded','failed','cancelled')
                ELSE false END) THEN
            RAISE EXCEPTION 'immutable effect identity or invalid transition' USING ERRCODE = '23514';
        END IF;
        NEW.updated_at := clock_timestamp();
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_operation BEFORE INSERT OR UPDATE ON operations
    FOR EACH ROW EXECUTE FUNCTION guard_operation();

-- Call only within the transaction that won the current transition or lease check.
CREATE FUNCTION append_event(p_tenant uuid, p_turn uuid, p_payload jsonb DEFAULT '{}')
RETURNS bigint LANGUAGE plpgsql SET search_path = pg_catalog, kestrel AS $$
DECLARE
    entry turns%ROWTYPE;
BEGIN
    UPDATE turns SET event_seq = event_seq + 1
     WHERE tenant_id = p_tenant AND turn_id = p_turn RETURNING * INTO STRICT entry;
    INSERT INTO turn_events(tenant_id,turn_id,event_id,status,stage,payload)
        VALUES (p_tenant,p_turn,entry.event_seq,entry.status,entry.stage,p_payload);
    RETURN entry.event_seq;
END $$;

-- Only the worker that still holds this lease may commit its accepted interpretation.
CREATE FUNCTION commit_success(
    p_tenant uuid, p_turn uuid, p_token uuid, p_state_id uuid,
    p_state jsonb, p_answer text, p_result uuid DEFAULT NULL,
    p_cohort uuid DEFAULT NULL, p_schema integer DEFAULT 1
) RETURNS bigint LANGUAGE plpgsql SET search_path = pg_catalog, kestrel AS $$
DECLARE
    entry turns%ROWTYPE;
BEGIN
    SELECT * INTO entry FROM turns
     WHERE tenant_id = p_tenant AND turn_id = p_turn
       AND status IN ('running','reconciling') AND lease_token = p_token
       AND lease_until > clock_timestamp() AND cancel_requested_at IS NULL FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'lease lost, cancellation or terminal turn' USING ERRCODE = 'K0002';
    END IF;
    INSERT INTO analysis_states(tenant_id,state_id,thread_id,turn_id,parent_state_id,
                                result_id,cohort_result_id,schema_version,state)
        SELECT p_tenant,p_state_id,entry.thread_id,p_turn,b.head_state_id,
               p_result,p_cohort,p_schema,p_state
          FROM branches b WHERE b.tenant_id = p_tenant AND b.branch_id = entry.branch_id;
    UPDATE turns SET status = 'succeeded', stage = 'complete', answer = p_answer,
                     lease_token = NULL, lease_until = NULL, finished_at = clock_timestamp()
        WHERE tenant_id = p_tenant AND turn_id = p_turn;
    UPDATE threads SET updated_at = clock_timestamp()
        WHERE tenant_id = p_tenant AND thread_id = entry.thread_id;
    PERFORM append_event(p_tenant,p_turn,jsonb_build_object('state_id',p_state_id));
    RETURN entry.expected_version + 1;
END $$;

-- Tenant fence for non-owner roles. The application must also enforce owner and object scope.
DO $$
DECLARE
    rel record;
BEGIN
    FOR rel IN SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname = 'kestrel' LOOP
        EXECUTE format('ALTER TABLE kestrel.%I ENABLE ROW LEVEL SECURITY', rel.tablename);
        EXECUTE format(
            'CREATE POLICY tenant_only ON kestrel.%I USING
                (tenant_id = nullif(current_setting(''kestrel.tenant_id'', true), '''')::uuid)
             WITH CHECK
                (tenant_id = nullif(current_setting(''kestrel.tenant_id'', true), '''')::uuid)',
            rel.tablename);
    END LOOP;
END $$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA kestrel FROM PUBLIC;
COMMIT;
