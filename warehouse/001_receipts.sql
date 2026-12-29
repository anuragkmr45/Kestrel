-- Install in the synthetic warehouse, independently of the control database.
BEGIN;
CREATE SCHEMA kestrel_jobs;
REVOKE ALL ON SCHEMA kestrel_jobs FROM PUBLIC;
CREATE TABLE kestrel_jobs.receipts (
    tenant_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    principal_id uuid NOT NULL,
    scope_ref text NOT NULL CHECK (length(scope_ref) BETWEEN 1 AND 256),
    request jsonb NOT NULL CHECK (jsonb_typeof(request)='object'
        AND octet_length(convert_to(request::text,'UTF8')) < 65536),
    status text NOT NULL CHECK (status IN ('computing','ready','stopped')),
    result_id uuid,
    payload jsonb,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    PRIMARY KEY (tenant_id, operation_id),
    UNIQUE (tenant_id, result_id),
    CHECK ((status='ready')=(result_id IS NOT NULL)),
    CHECK ((status='ready')=(payload IS NOT NULL)),
    CHECK (payload IS NULL OR (jsonb_typeof(payload)='array' AND
        jsonb_array_length(payload) BETWEEN 1 AND 100 AND
        octet_length(convert_to(payload::text,'UTF8')) <= 1048576))
);
ALTER TABLE kestrel_jobs.receipts ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_receipt ON kestrel_jobs.receipts USING (
    tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
    AND principal_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
    AND scope_ref=nullif(current_setting('kestrel.scope_ref',true),'')
);
CREATE FUNCTION kestrel_jobs.protect_receipt() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF OLD.status='computing' AND NEW.status='ready' AND OLD.revoked_at IS NULL
        AND (to_jsonb(NEW) - ARRAY['status','payload','result_id']) =
            (to_jsonb(OLD) - ARRAY['status','payload','result_id']) THEN
        RETURN NEW;
    END IF;
    IF OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
       AND (to_jsonb(NEW)-'revoked_at') = (to_jsonb(OLD)-'revoked_at') THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'immutable receipt' USING ERRCODE='23514';
END $$;
CREATE TRIGGER receipt_guard BEFORE UPDATE ON kestrel_jobs.receipts
    FOR EACH ROW EXECUTE FUNCTION kestrel_jobs.protect_receipt();
REVOKE ALL ON FUNCTION kestrel_jobs.protect_receipt() FROM PUBLIC;
COMMIT;
