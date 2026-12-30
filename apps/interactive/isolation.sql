-- Preserve undelivered history and the original service state. A separate
-- reviewed operator decision can only isolate the final dispatch of a closed
-- resident service. No credential, command payload or generated text is stored.
CREATE TABLE kestrel.retired_dispatch (
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    command_id uuid NOT NULL,
    runtime_id uuid NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal>0),
    mac_review text NOT NULL UNIQUE CHECK (mac_review ~ '^MAC-RESIDENT-[0-9]{3}[A-Z]?$'),
    gpu_review text NOT NULL UNIQUE CHECK (gpu_review ~ '^GPU-CONTINUOUS-[0-9]{3}[A-Z]?$'),
    reviewed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(tenant_id,owner_id,command_id),
    UNIQUE(tenant_id,owner_id,runtime_id),
    FOREIGN KEY(tenant_id,owner_id,command_id) REFERENCES kestrel.live_requests,
    FOREIGN KEY(tenant_id,owner_id,runtime_id) REFERENCES kestrel.live_service
);
REVOKE ALL ON kestrel.retired_dispatch FROM PUBLIC,k_api,k_worker;
ALTER TABLE kestrel.retired_dispatch ENABLE ROW LEVEL SECURITY;

CREATE INDEX live_unknown ON kestrel.live_requests(tenant_id,owner_id,thread_id)
    WHERE phase='unknown';

CREATE FUNCTION kestrel.guard_retired_dispatch() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF TG_OP<>'INSERT' OR current_user<>'k_control_owner' THEN
        RAISE EXCEPTION 'Immutable operator review';
    END IF;
    PERFORM pg_advisory_xact_lock(196023,56);
    IF EXISTS(SELECT FROM kestrel.live_sessions WHERE available)
       OR EXISTS(SELECT FROM kestrel.live_service WHERE state IN ('connected','rotating'))
       OR EXISTS(SELECT FROM kestrel.live_requests WHERE finished_at IS NULL)
       OR NOT EXISTS (
        SELECT FROM kestrel.live_requests r
            JOIN kestrel.live_service s USING(tenant_id,owner_id,runtime_id)
            JOIN kestrel.live_sessions l USING(tenant_id,owner_id,runtime_id)
            JOIN kestrel.live_operator o USING(tenant_id,owner_id)
        WHERE (r.tenant_id,r.owner_id,r.command_id,r.runtime_id)=
              (NEW.tenant_id,NEW.owner_id,NEW.command_id,NEW.runtime_id)
          AND r.mode=l.mode AND s.state='unsettled' AND NOT l.available
          AND r.phase='unknown' AND r.dispatched AND NOT r.accounted
          AND NOT r.cancel_requested AND r.deadline<=clock_timestamp()
          AND r.finished_at<=s.changed_at AND s.started_at<=r.admitted_at
          AND r.input_tokens IS NULL AND r.output_tokens IS NULL AND r.model_ms IS NULL
          AND (SELECT count(*) FROM kestrel.live_requests p
               WHERE p.runtime_id=r.runtime_id AND p.dispatched)=NEW.ordinal
          AND NOT EXISTS(SELECT FROM kestrel.live_requests p
               WHERE p.runtime_id=r.runtime_id AND p.command_id<>r.command_id
                 AND (p.admitted_at>=r.admitted_at OR (p.dispatched AND NOT p.accounted)))
       )
    THEN RAISE EXCEPTION 'Ineligible historical dispatch'; END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.guard_retired_dispatch() FROM PUBLIC;
CREATE TRIGGER guard_retired BEFORE INSERT OR UPDATE OR DELETE ON kestrel.retired_dispatch
    FOR EACH ROW EXECUTE FUNCTION kestrel.guard_retired_dispatch();

-- Include archived threads in the safety check. No identifiers or evidence are
-- returned. A normal attachment cannot inherit this exception.
CREATE FUNCTION kestrel.live_attachable(candidate uuid,resident boolean) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
    SELECT kestrel.live_owner_allowed()
      AND NOT EXISTS(SELECT FROM kestrel.live_sessions WHERE available)
      AND NOT EXISTS(SELECT FROM kestrel.live_service
                     WHERE state IN ('connected','rotating') OR runtime_id=candidate)
      AND NOT EXISTS(SELECT FROM kestrel.live_requests r
        WHERE r.runtime_id=candidate OR r.finished_at IS NULL
           OR (r.phase='unknown' AND (resident IS NOT TRUE OR NOT EXISTS(
              SELECT FROM kestrel.retired_dispatch d WHERE
                (r.tenant_id,r.owner_id,r.command_id,r.runtime_id)=
                (d.tenant_id,d.owner_id,d.command_id,d.runtime_id)))))
$$;
REVOKE ALL ON FUNCTION kestrel.live_attachable(uuid,boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kestrel.live_attachable(uuid,boolean) TO k_worker;

-- Backstop the API's lock even when a client attempts to post directly.
CREATE FUNCTION kestrel.guard_frozen_conversation() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    IF EXISTS(SELECT FROM kestrel.live_requests r WHERE r.phase='unknown'
            AND (r.tenant_id,r.owner_id)=(NEW.tenant_id,NEW.owner_id)
            AND (r.runtime_id=NEW.runtime_id OR r.thread_id=NEW.thread_id))
    THEN RAISE EXCEPTION 'Unresolved conversation'; END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.guard_frozen_conversation() FROM PUBLIC;
CREATE TRIGGER guard_conversation BEFORE INSERT ON kestrel.live_requests
    FOR EACH ROW EXECUTE FUNCTION kestrel.guard_frozen_conversation();
