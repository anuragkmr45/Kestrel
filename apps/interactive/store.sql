-- Only the standalone interactive project installs this development extension.
-- Keep the original application identities, thread ownership and catalogue checks.
CREATE TABLE kestrel.live_operator (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    scope_ref text NOT NULL,
    UNIQUE (tenant_id,owner_id),
    FOREIGN KEY(tenant_id,owner_id) REFERENCES kestrel.principals
);
GRANT SELECT ON kestrel.live_operator TO k_worker;
CREATE FUNCTION kestrel.live_owner_allowed() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
  SET search_path=pg_catalog AS $$
  SELECT EXISTS (SELECT FROM kestrel.live_operator
    WHERE tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
      AND owner_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
      AND scope_ref=current_setting('kestrel.scope_ref',true))
$$;
REVOKE ALL ON FUNCTION kestrel.live_owner_allowed() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kestrel.live_owner_allowed() TO k_api,k_worker;

CREATE TABLE kestrel.live_sessions (
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    runtime_id uuid NOT NULL,
    mode text NOT NULL CHECK(mode IN ('live','local_test')),
    expires_at timestamptz NOT NULL,
    catalogue_id uuid NOT NULL,
    seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    available boolean NOT NULL DEFAULT false,
    PRIMARY KEY(tenant_id, owner_id),
    FOREIGN KEY(tenant_id,owner_id) REFERENCES kestrel.principals
);

CREATE TABLE kestrel.live_requests (
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    position integer NOT NULL CHECK(position BETWEEN 1 AND 10000),
    command_id uuid NOT NULL,
    correlation_id uuid NOT NULL DEFAULT gen_random_uuid(),
    runtime_id uuid NOT NULL,
    mode text NOT NULL CHECK(mode IN ('live','local_test')),
    question text NOT NULL CHECK(length(question) BETWEEN 1 AND 500),
    focus oid,
    parent_id uuid,
    admitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    auth_until timestamptz NOT NULL,
    deadline timestamptz NOT NULL,
    policy_revision uuid NOT NULL,
    scope_version uuid NOT NULL,
    catalogue_id uuid NOT NULL,
    expires_at timestamptz NOT NULL,
    cancel_requested boolean NOT NULL DEFAULT false,
    phase text NOT NULL DEFAULT 'queued' CHECK(phase IN
        ('queued','preparing','probing','generating','executing','answered','clarify',
         'unsupported','cancelled','failed','unknown')),
    dispatched boolean NOT NULL DEFAULT false,
    accounted boolean NOT NULL DEFAULT false,
    input_tokens integer CHECK(input_tokens BETWEEN 1 AND 6144),
    output_tokens integer CHECK(output_tokens BETWEEN 1 AND 2048),
    model_ms integer CHECK(model_ms BETWEEN 0 AND 120000),
    result jsonb CHECK(octet_length(result::text) <= 32768),
    message text CHECK(length(message) <= 750),
    finished_at timestamptz,
    PRIMARY KEY(tenant_id,owner_id,command_id),
    UNIQUE(tenant_id,thread_id,position),
    FOREIGN KEY(tenant_id,owner_id,parent_id) REFERENCES kestrel.live_requests(tenant_id,owner_id,command_id),
    UNIQUE(correlation_id),
    FOREIGN KEY(tenant_id,thread_id) REFERENCES kestrel.threads,
    FOREIGN KEY(tenant_id,owner_id) REFERENCES kestrel.principals,
    CHECK(auth_until > admitted_at AND deadline <= auth_until AND deadline <= admitted_at + interval '100 seconds'),
    CHECK(NOT accounted OR dispatched),
    CHECK(phase NOT IN ('answered','clarify','unsupported') OR
          (accounted AND input_tokens IS NOT NULL AND output_tokens IS NOT NULL AND model_ms IS NOT NULL)),
    CHECK((phase IN ('answered','clarify','unsupported','cancelled','failed','unknown')) = (finished_at IS NOT NULL)),
    CHECK((phase='answered') = (result IS NOT NULL))
);
CREATE UNIQUE INDEX live_one_operation ON kestrel.live_requests(tenant_id,owner_id)
  WHERE finished_at IS NULL;
CREATE INDEX live_sources ON kestrel.live_requests(tenant_id,owner_id,thread_id,position DESC)
  WHERE phase='answered';

CREATE TABLE kestrel.live_cards (
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    card_id uuid NOT NULL,
    command_id uuid NOT NULL,
    board text NOT NULL CHECK(length(board) BETWEEN 1 AND 64),
    chart text NOT NULL CHECK(chart IN ('bar','line','table','kpi','stacked','histogram')),
    revision integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(tenant_id,owner_id,card_id),
    UNIQUE(tenant_id,owner_id,board,command_id),
    FOREIGN KEY(tenant_id,owner_id,command_id)
        REFERENCES kestrel.live_requests(tenant_id,owner_id,command_id)
);

ALTER TABLE kestrel.live_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE kestrel.live_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE kestrel.live_cards ENABLE ROW LEVEL SECURITY;
CREATE POLICY live_owner ON kestrel.live_sessions USING (
    tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
    AND owner_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
    AND kestrel.live_owner_allowed()
);
CREATE POLICY live_owner ON kestrel.live_requests USING (
    tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
    AND owner_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
    AND kestrel.live_owner_allowed()
    AND EXISTS (SELECT FROM kestrel.threads t
        WHERE (t.tenant_id,t.owner_id,t.thread_id)=(live_requests.tenant_id,live_requests.owner_id,live_requests.thread_id)
          AND t.archived_at IS NULL)
);
CREATE POLICY live_owner ON kestrel.live_cards USING (
    tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
    AND owner_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
    AND kestrel.live_owner_allowed()
    AND current_setting('kestrel.view_dashboard',true)='true'
);

CREATE FUNCTION kestrel.guard_live_request() RETURNS trigger
  LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF OLD.finished_at IS NOT NULL OR (OLD.dispatched AND NOT NEW.dispatched)
        OR (OLD.accounted AND NOT NEW.accounted)
        OR (OLD.cancel_requested AND NOT NEW.cancel_requested)
        OR (NEW.dispatched AND NOT OLD.dispatched AND
            (OLD.phase<>'probing' OR NEW.phase<>'generating' OR NEW.cancel_requested))
        OR (NEW.phase='generating' AND NOT NEW.dispatched)
        OR (NEW.phase IN ('executing','answered','clarify','unsupported') AND
            (NOT NEW.accounted OR NEW.cancel_requested OR clock_timestamp()>=NEW.deadline))
        OR (NEW.phase NOT IN ('failed','unknown','cancelled') AND NEW.phase<>OLD.phase AND
            (OLD.phase,NEW.phase) NOT IN (
              ('queued','preparing'),('preparing','probing'),('probing','generating'),
              ('generating','executing'),('executing','answered'),
              ('executing','clarify'),('executing','unsupported')))
        OR (NEW.phase IN ('failed','cancelled') AND NEW.dispatched AND NOT NEW.accounted)
        OR (NEW.phase='unknown' AND (NOT NEW.dispatched OR NEW.accounted))
    THEN RAISE EXCEPTION 'Invalid live transition'; END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.guard_live_request() FROM PUBLIC;
CREATE TRIGGER guard_live BEFORE UPDATE ON kestrel.live_requests
    FOR EACH ROW EXECUTE FUNCTION kestrel.guard_live_request();
GRANT SELECT ON kestrel.live_sessions,kestrel.live_requests TO k_api,k_worker;
GRANT INSERT,UPDATE ON kestrel.live_sessions TO k_worker;
GRANT INSERT(tenant_id,owner_id,thread_id,position,command_id,runtime_id,mode,question,
    auth_until,deadline,policy_revision,scope_version,catalogue_id,expires_at,focus,parent_id),
    UPDATE(cancel_requested) ON kestrel.live_requests TO k_api;
GRANT UPDATE(phase,dispatched,accounted,input_tokens,output_tokens,model_ms,
             result,message,finished_at) ON kestrel.live_requests TO k_worker;
GRANT SELECT,INSERT,UPDATE(chart,board,revision,command_id) ON kestrel.live_cards TO k_api;
