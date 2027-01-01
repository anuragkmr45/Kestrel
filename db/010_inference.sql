-- R08 / K24. No text, proposals, service secrets or credential material.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;

CREATE TABLE kestrel.inference_attempts (
    tenant_id uuid NOT NULL,
    turn_id uuid NOT NULL,
    attempt_id uuid NOT NULL,
    runtime_id uuid NOT NULL,
    correlation_id uuid NOT NULL,
    lease_attempt integer NOT NULL CHECK (lease_attempt > 0),
    transport smallint NOT NULL CHECK (transport BETWEEN 1 AND 6),
    call_kind text NOT NULL CHECK (call_kind IN ('health','analysis','repair')),
    call_attempt smallint NOT NULL CHECK (call_attempt BETWEEN 1 AND 2),
    status text NOT NULL CHECK (status IN
        ('probe','issued','unknown','not_sent','rejected','invalid','answered','terminated')),
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    ended_at timestamptz,
    termination_proof uuid UNIQUE,
    retired_command uuid UNIQUE,
    replacement_run uuid,
    PRIMARY KEY (tenant_id,turn_id,attempt_id),
    UNIQUE (tenant_id,turn_id,transport),
    UNIQUE (tenant_id,turn_id,call_kind,call_attempt),
    FOREIGN KEY (tenant_id,turn_id) REFERENCES turns,
    CHECK ((call_kind='health')=(status='probe')),
    CHECK ((status='terminated')=(termination_proof IS NOT NULL)),
    CHECK ((status='terminated')=(retired_command IS NOT NULL)),
    CHECK ((status='terminated')=(replacement_run IS NOT NULL)),
    CHECK (replacement_run<>runtime_id),
    CHECK ((status IN ('probe','issued','unknown'))=(ended_at IS NULL)),
    CHECK (ended_at IS NULL OR ended_at>=started_at)
);
-- One development deployment. The unique index sees contenders across all
-- principals and tenants, even when RLS hides the incumbent's row.
CREATE UNIQUE INDEX one_active_inference ON inference_attempts ((1))
    WHERE status IN ('issued','unknown');
CREATE UNIQUE INDEX retired_runtime ON inference_attempts (runtime_id)
    WHERE status='terminated';
ALTER TABLE inference_attempts ENABLE ROW LEVEL SECURITY;
CREATE POLICY private_attempt ON inference_attempts TO k_worker USING (
    tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
    AND EXISTS (SELECT FROM turns t WHERE
        (t.tenant_id,t.turn_id)=(inference_attempts.tenant_id,inference_attempts.turn_id)
        AND t.admitted_policy=current_setting('kestrel.policy_revision',true)
        AND t.admitted_scope=current_setting('kestrel.scope_ref',true))
);
GRANT SELECT (tenant_id,turn_id,attempt_id,runtime_id,correlation_id,lease_attempt,
              transport,call_kind,call_attempt,status,started_at,ended_at)
    ON inference_attempts TO k_worker;
GRANT INSERT (tenant_id,turn_id,attempt_id,runtime_id,correlation_id,lease_attempt,
              transport,call_kind,call_attempt,status) ON inference_attempts TO k_worker;
GRANT UPDATE (status) ON inference_attempts TO k_worker;

-- Serialize retirement with admission even when the old attempt belongs to
-- another tenant. Only a yes/no eligibility result crosses the RLS boundary.
CREATE FUNCTION kestrel.runtime_allowed(candidate uuid) RETURNS boolean LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(8121,24);
    RETURN NOT EXISTS (SELECT FROM kestrel.inference_attempts
                       WHERE runtime_id=candidate AND status='terminated');
END $$;
REVOKE ALL ON FUNCTION kestrel.runtime_allowed(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kestrel.runtime_allowed(uuid) TO k_worker;

CREATE FUNCTION kestrel.guard_inference() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,kestrel AS $$
DECLARE
    task turns%ROWTYPE;
    token uuid := nullif(current_setting('kestrel.lease_token',true),'')::uuid;
BEGIN
    IF current_user <> 'k_worker' THEN RETURN NEW; END IF;
    SELECT * INTO task FROM turns
    WHERE (tenant_id,turn_id)=(NEW.tenant_id,NEW.turn_id)
        AND status='running' AND lease_token=token AND attempt=NEW.lease_attempt
        AND correlation_id=NEW.correlation_id AND catalogue_id IS NOT NULL
    FOR UPDATE;
    IF NOT FOUND OR task.lease_until<=clock_timestamp() THEN
        RAISE EXCEPTION 'lost inference lease' USING ERRCODE='K0002';
    END IF;
    IF TG_OP='UPDATE' THEN
        IF OLD.status<>'issued' OR NEW.status NOT IN ('unknown','not_sent','rejected','answered','invalid')
            OR task.checkpoint->>'proposal_ref' IS DISTINCT FROM NEW.attempt_id::text THEN
            RAISE EXCEPTION 'stale inference attempt' USING ERRCODE='K0003';
        END IF;
        IF NEW.status='unknown' THEN RETURN NEW; END IF;
        NEW.ended_at:=clock_timestamp();
    ELSE
        IF task.stage<>'plan'
            OR NOT runtime_allowed(NEW.runtime_id)
            OR NEW.status<>(CASE WHEN NEW.call_kind='health' THEN 'probe' ELSE 'issued' END)
            OR NEW.transport<>coalesce((task.checkpoint#>>'{attempts,transport}')::integer,0)+1
            OR EXISTS (SELECT FROM operations WHERE (tenant_id,turn_id)=(NEW.tenant_id,NEW.turn_id))
            OR EXISTS (SELECT FROM inference_attempts i
                WHERE (i.tenant_id,i.turn_id)=(NEW.tenant_id,NEW.turn_id)
                  AND (i.status IN ('issued','unknown','answered','terminated') OR i.runtime_id<>NEW.runtime_id))
            OR (NEW.call_kind='repair' AND NOT EXISTS (
                SELECT FROM inference_attempts i WHERE (i.tenant_id,i.turn_id)=(NEW.tenant_id,NEW.turn_id)
                  AND i.call_kind='analysis' AND i.status='invalid'))
            OR (NEW.call_attempt=2 AND NOT EXISTS (
                SELECT FROM inference_attempts i WHERE (i.tenant_id,i.turn_id)=(NEW.tenant_id,NEW.turn_id)
                  AND i.call_kind=NEW.call_kind AND i.call_attempt=1 AND i.status IN ('not_sent','probe')))
        THEN
            RAISE EXCEPTION 'invalid inference transition' USING ERRCODE='K0003';
        END IF;
    END IF;
    IF task.cancel_requested_at IS NOT NULL OR task.deadline_at IS NULL OR task.deadline_at<=clock_timestamp() THEN
        RAISE EXCEPTION 'inactive inference' USING ERRCODE='K0004';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_inference BEFORE INSERT OR UPDATE ON inference_attempts
    FOR EACH ROW EXECUTE FUNCTION kestrel.guard_inference();

CREATE FUNCTION kestrel.guard_outstanding_model() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,kestrel AS $$
BEGIN
    IF current_user<>'k_worker' THEN RETURN NEW; END IF;
    IF EXISTS (
        SELECT FROM inference_attempts i
        WHERE (i.tenant_id,i.turn_id)=(NEW.tenant_id,NEW.turn_id)
          AND i.status IN ('issued','unknown')) THEN
        RAISE EXCEPTION 'unresolved model admission' USING ERRCODE='K0003';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER no_effect_during_generation BEFORE INSERT OR UPDATE ON operations
    FOR EACH ROW WHEN (NEW.status IN ('reserved','dispatching'))
    EXECUTE FUNCTION kestrel.guard_outstanding_model();
CREATE TRIGGER no_resume_during_generation BEFORE UPDATE OF status ON turns
    FOR EACH ROW WHEN (NEW.status<>'reconciling' AND OLD.status<>NEW.status)
    EXECUTE FUNCTION kestrel.guard_outstanding_model();

CREATE FUNCTION kestrel.report_revoked_model() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,kestrel AS $$
BEGIN
    IF current_user IN ('k_worker','k_api') THEN RETURN NULL; END IF;
    IF EXISTS (
        SELECT FROM inference_attempts i
        WHERE (i.tenant_id,i.turn_id)=(NEW.tenant_id,NEW.turn_id)
          AND i.status IN ('issued','unknown')) THEN
        INSERT INTO audit(tenant_id,audit_id,principal_id,turn_id,action,decision,policy_revision,trace_ref)
        SELECT NEW.tenant_id,gen_random_uuid(),h.owner_id,NEW.turn_id,'reconcile_model',
               'review_required',NEW.admitted_policy,NEW.correlation_id::text FROM threads h
        WHERE h.tenant_id=NEW.tenant_id AND h.thread_id=NEW.thread_id
          AND OLD.reason_code IS DISTINCT FROM 'recovery_review';
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER report_revoked_model AFTER UPDATE OF status ON turns
    FOR EACH ROW WHEN (NEW.status='denied' AND OLD.status<>NEW.status)
    EXECUTE FUNCTION kestrel.report_revoked_model();

-- Independent operator only. Prior to invoking this, fence the old sender,
-- withdraw the route and verify termination of the exact resident run. The
-- supplied proof is an opaque reference into the trusted operator record.
CREATE FUNCTION kestrel.confirm_termination(
    tenant uuid, turn_key uuid, attempt_key uuid, runtime_key uuid, correlation uuid,
    ordinal integer, command_key uuid, replacement uuid, observed timestamptz, proof uuid
) RETURNS boolean LANGUAGE plpgsql SET search_path=pg_catalog,kestrel AS $$
DECLARE task turns%ROWTYPE;
BEGIN
    SELECT * INTO task FROM turns WHERE tenant_id=tenant AND turn_id=turn_key FOR UPDATE;
    IF NOT FOUND OR proof IS NULL OR task.correlation_id IS DISTINCT FROM correlation
       OR task.status NOT IN ('reconciling','denied')
       OR task.checkpoint->>'proposal_ref' IS DISTINCT FROM attempt_key::text
       OR command_key IS NULL OR replacement IS NULL OR replacement=runtime_key
       OR observed IS NULL OR observed>clock_timestamp()
       OR observed<clock_timestamp()-interval '5 minutes' THEN RETURN false; END IF;
    IF NOT runtime_allowed(replacement) OR NOT runtime_allowed(runtime_key) THEN RETURN false; END IF;
    IF (SELECT count(*) FROM inference_attempts i
        WHERE (i.tenant_id,i.turn_id)=(tenant,turn_key) AND i.call_kind<>'health'
          AND i.status NOT IN ('not_sent','rejected'))<>1 THEN RETURN false; END IF;
    UPDATE inference_attempts SET status='terminated',ended_at=observed,termination_proof=proof,
        retired_command=command_key,replacement_run=replacement
    WHERE tenant_id=tenant AND turn_id=turn_key AND attempt_id=attempt_key
      AND transport=ordinal
      AND runtime_id=runtime_key AND correlation_id=correlation AND started_at<=observed
      AND status IN ('issued','unknown');
    IF NOT FOUND THEN RETURN false; END IF;
    INSERT INTO audit(tenant_id,audit_id,principal_id,turn_id,action,decision,policy_revision,trace_ref)
    SELECT tenant,gen_random_uuid(),h.owner_id,turn_key,'reconcile_model','terminated',
           task.admitted_policy,correlation::text
      FROM threads h WHERE h.tenant_id=tenant AND h.thread_id=task.thread_id;
    RETURN true;
END $$;
REVOKE ALL ON FUNCTION kestrel.guard_inference(), kestrel.guard_outstanding_model(),
    kestrel.report_revoked_model(),
    kestrel.confirm_termination(uuid,uuid,uuid,uuid,uuid,integer,uuid,uuid,timestamptz,uuid) FROM PUBLIC;
COMMIT;
