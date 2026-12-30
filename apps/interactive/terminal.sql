-- A typed, independently reconciled personal rejection is a failed turn.
-- Old failures and uncertain dispatches keep their original meaning.
ALTER TABLE kestrel.live_requests
    ADD COLUMN model_rejected boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT rejected_turn CHECK(NOT model_rejected OR (
        phase='failed' AND dispatched AND accounted AND NOT cancel_requested
        AND finished_at IS NOT NULL AND message IS NOT NULL AND result IS NULL
        AND input_tokens IS NOT NULL AND output_tokens IS NOT NULL AND model_ms IS NOT NULL
    ));

CREATE FUNCTION kestrel.guard_rejection() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF OLD.model_rejected OR NOT NEW.model_rejected OR OLD.phase<>'generating'
       OR NOT OLD.dispatched OR OLD.accounted OR OLD.cancel_requested
       OR OLD.deadline<=clock_timestamp() OR NOT EXISTS (
            SELECT FROM kestrel.live_service s JOIN kestrel.live_sessions l
                USING (tenant_id,owner_id,runtime_id)
            WHERE (s.tenant_id,s.owner_id,s.runtime_id)=(OLD.tenant_id,OLD.owner_id,OLD.runtime_id)
              AND l.mode=OLD.mode AND l.available AND l.expires_at>clock_timestamp()
              AND s.state='connected' AND s.ends_at>clock_timestamp()
       )
    THEN RAISE EXCEPTION 'Invalid terminal rejection'; END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.guard_rejection() FROM PUBLIC;
CREATE TRIGGER guard_rejection BEFORE UPDATE OF model_rejected ON kestrel.live_requests
    FOR EACH ROW EXECUTE FUNCTION kestrel.guard_rejection();
GRANT UPDATE(model_rejected) ON kestrel.live_requests TO k_worker;
