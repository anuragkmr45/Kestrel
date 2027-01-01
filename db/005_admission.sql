-- Add trusted submission context. Legacy rows remain unavailable until reauthorized.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;
ALTER TABLE turns ADD COLUMN correlation_id uuid NOT NULL DEFAULT gen_random_uuid(),
    ADD COLUMN admitted_scope text,
    ADD COLUMN admitted_policy text;
GRANT INSERT (correlation_id, admitted_scope, admitted_policy) ON turns TO k_api;

-- Count at most the configured global queue depth, never enumerate other owners.
CREATE INDEX active_capacity ON turns (tenant_id,turn_id)
    WHERE status IN ('queued','running','needs_input','reconciling');
CREATE FUNCTION kestrel.capacity_available() RETURNS boolean LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(8121,1);
    RETURN (SELECT count(*) FROM (SELECT FROM kestrel.turns
        WHERE status IN ('queued','running','needs_input','reconciling') LIMIT 20) current_queue) < 20;
END $$;
REVOKE ALL ON FUNCTION kestrel.capacity_available() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kestrel.capacity_available() TO k_api;

CREATE FUNCTION kestrel.retain_commands() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog AS $$
BEGIN
    UPDATE kestrel.idempotency SET retain_until=NEW.finished_at + interval '168 hours'
      WHERE tenant_id=NEW.tenant_id AND receipt->>'turn_id'=NEW.turn_id::text
        AND retain_until IS NULL;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.retain_commands() FROM PUBLIC;
CREATE TRIGGER close_receipts AFTER UPDATE OF status ON turns
    FOR EACH ROW WHEN (OLD.finished_at IS NULL AND NEW.finished_at IS NOT NULL)
    EXECUTE FUNCTION kestrel.retain_commands();
COMMIT;
