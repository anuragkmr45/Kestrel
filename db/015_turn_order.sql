-- K09. Keep an admission after the previous committed turn, even if the
-- admission transaction began earlier. Existing timestamps stay unchanged.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;
CREATE FUNCTION kestrel.order_new_turn() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE
    previous_at timestamptz;
BEGIN
    -- guard_turn has already serialized this branch FOR UPDATE. As in the
    -- normal admission path the lock is held until the transaction finishes.
    SELECT t.created_at INTO previous_at FROM kestrel.turns t
      WHERE t.tenant_id=NEW.tenant_id AND t.branch_id=NEW.branch_id
      ORDER BY t.created_at DESC,t.turn_id DESC LIMIT 1;
    NEW.created_at := greatest(clock_timestamp(), previous_at + interval '1 microsecond');
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.order_new_turn() FROM PUBLIC;
-- PostgreSQL executes BEFORE triggers of the same kind by name. This follows
-- guard_turn. No role receives permission to supply or rewrite admission time.
CREATE TRIGGER order_new_turn BEFORE INSERT ON kestrel.turns
    FOR EACH ROW WHEN (current_user = 'k_api') EXECUTE FUNCTION kestrel.order_new_turn();
COMMIT;
