-- A previously accepted result stays readable. It cannot seed a new branch or
-- dashboard edit while its source conversation has an unresolved generation.
CREATE FUNCTION kestrel.live_source_open(command uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
    SELECT EXISTS(SELECT FROM kestrel.live_requests r WHERE r.command_id=command
      AND r.phase='answered' AND NOT EXISTS(
        SELECT FROM kestrel.live_requests u WHERE u.phase='unknown'
          AND (r.tenant_id,r.owner_id,r.thread_id)=(u.tenant_id,u.owner_id,u.thread_id)))
$$;
REVOKE ALL ON FUNCTION kestrel.live_source_open(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kestrel.live_source_open(uuid) TO k_api;

CREATE FUNCTION kestrel.guard_live_source() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF TG_TABLE_NAME='live_requests' THEN
        IF NEW.parent_id IS NOT NULL AND NOT kestrel.live_source_open(NEW.parent_id)
        THEN RAISE EXCEPTION 'Branch source unavailable'; END IF;
    ELSIF NOT kestrel.live_source_open(NEW.command_id)
       OR (TG_OP='UPDATE' AND NOT kestrel.live_source_open(OLD.command_id))
    THEN RAISE EXCEPTION 'Card source unavailable'; END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.guard_live_source() FROM PUBLIC;
CREATE TRIGGER guard_live_parent BEFORE INSERT ON kestrel.live_requests
    FOR EACH ROW WHEN (NEW.parent_id IS NOT NULL) EXECUTE FUNCTION kestrel.guard_live_source();
CREATE TRIGGER guard_live_card_source BEFORE INSERT OR UPDATE ON kestrel.live_cards
    FOR EACH ROW EXECUTE FUNCTION kestrel.guard_live_source();
