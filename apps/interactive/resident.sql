-- Additive extension. Only a dedicated, authenticated foreground operator can write.
CREATE TABLE kestrel.live_service (
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    runtime_id uuid NOT NULL,
    started_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    epoch integer NOT NULL CHECK(epoch>=1),
    state text NOT NULL CHECK(state IN
        ('connected','rotating','expired','withdrawn','interrupted','unsettled')),
    changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK(ends_at=started_at+interval '21600 seconds'),
    PRIMARY KEY(tenant_id,owner_id,runtime_id),
    FOREIGN KEY(tenant_id,owner_id) REFERENCES kestrel.principals
);
ALTER TABLE kestrel.live_service ENABLE ROW LEVEL SECURITY;
CREATE POLICY service_owner ON kestrel.live_service USING (
    tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
    AND owner_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
    AND kestrel.live_owner_allowed()
);
GRANT SELECT ON kestrel.live_service TO k_api,k_worker;
GRANT INSERT, UPDATE(epoch,state,changed_at) ON kestrel.live_service TO k_worker;
CREATE FUNCTION kestrel.guard_live_service() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        IF NEW.state<>'connected' OR NEW.started_at>clock_timestamp()+interval '30 seconds'
           OR NEW.started_at<clock_timestamp()-interval '60 seconds'
        THEN RAISE EXCEPTION 'Outside service start'; END IF;
    ELSIF OLD.state NOT IN ('connected','rotating')
       OR (NEW.state='connected' AND (OLD.state<>'rotating' OR NEW.epoch<>OLD.epoch+1))
       OR (NEW.state='rotating' AND OLD.state<>'connected')
       OR (NEW.state<>'connected' AND NEW.epoch<>OLD.epoch)
    THEN RAISE EXCEPTION 'Invalid service transition'; END IF;
    IF NEW.state IN ('connected','rotating') AND NEW.ends_at<=clock_timestamp()
    THEN RAISE EXCEPTION 'Expired service'; END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.guard_live_service() FROM PUBLIC;
CREATE TRIGGER guard_service BEFORE INSERT OR UPDATE ON kestrel.live_service
    FOR EACH ROW EXECUTE FUNCTION kestrel.guard_live_service();
CREATE INDEX service_dispatched ON kestrel.live_requests(tenant_id,owner_id,runtime_id,admitted_at,position)
    WHERE dispatched;
