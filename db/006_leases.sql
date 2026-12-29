-- No payload is placed on the notification channel. Always read events through RLS.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;
CREATE FUNCTION kestrel.wake_streams() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    PERFORM pg_notify('kestrel_progress','');
    RETURN NULL;
END $$;
CREATE TRIGGER wake_streams AFTER INSERT ON turn_events FOR EACH ROW
    EXECUTE FUNCTION kestrel.wake_streams();

-- A stale worker cannot write even a heartbeat or a checkpoint via a late callback.
CREATE FUNCTION kestrel.fence_worker() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,kestrel AS $$
DECLARE token uuid := nullif(current_setting('kestrel.lease_token',true),'')::uuid;
BEGIN
    IF current_user <> 'k_worker' THEN RETURN NEW; END IF;
    IF NEW.lease_token IS DISTINCT FROM OLD.lease_token AND NEW.lease_token IS NOT NULL THEN
        IF NEW.lease_token IS DISTINCT FROM token OR NEW.lease_until <= clock_timestamp()
           OR NEW.attempt <> OLD.attempt+1
           OR NOT ((OLD.status='queued' AND NEW.status='running')
                   OR (OLD.status IN ('running','reconciling') AND NEW.status='reconciling'
                       AND (OLD.lease_until IS NULL OR OLD.lease_until <= clock_timestamp()))) THEN
            RAISE EXCEPTION 'invalid claim' USING ERRCODE='K0002';
        END IF;
    ELSIF NEW.event_seq=OLD.event_seq+1 AND OLD.status NOT IN ('running','reconciling')
          AND (to_jsonb(NEW)-'event_seq')=(to_jsonb(OLD)-'event_seq') THEN
        -- append_event after a terminal or paused write in the same transaction.
        IF nullif(current_setting('kestrel.final_event',true),'') IS DISTINCT FROM OLD.turn_id::text THEN
            RAISE EXCEPTION 'invalid event' USING ERRCODE='K0002';
        END IF;
        PERFORM set_config('kestrel.final_event','',true);
    ELSIF OLD.status NOT IN ('running','reconciling') OR token IS NULL OR OLD.lease_token IS DISTINCT FROM token
          OR OLD.lease_until IS NULL OR OLD.lease_until<=clock_timestamp() THEN
        RAISE EXCEPTION 'lost lease' USING ERRCODE='K0002';
    END IF;
    IF OLD.status IN ('running','reconciling') AND NEW.status NOT IN ('running','reconciling') THEN
        PERFORM set_config('kestrel.final_event',OLD.turn_id::text,true);
    END IF;
    IF NEW.status='succeeded' AND (OLD.deadline_at IS NULL OR OLD.deadline_at<=clock_timestamp()) THEN
        RAISE EXCEPTION 'deadline expired' USING ERRCODE='K0004';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER fence_worker BEFORE UPDATE ON turns FOR EACH ROW
    EXECUTE FUNCTION kestrel.fence_worker();
REVOKE ALL ON FUNCTION kestrel.fence_worker(),kestrel.wake_streams() FROM PUBLIC;
COMMIT;
