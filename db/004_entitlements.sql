-- R04. Role policy lives independently of the bearer token and of identity ownership.
BEGIN;
SET LOCAL search_path = pg_catalog, kestrel;
CREATE TABLE kestrel.entitlements (
    tenant_id uuid NOT NULL,
    principal_id uuid NOT NULL,
    role_name text NOT NULL CHECK (role_name IN
        ('business_analyst', 'restricted_viewer', 'administrator', 'data_steward')),
    scope_ref text NOT NULL CHECK (scope_ref ~ '^[a-z][a-z0-9_:-]{0,127}$'),
    can_analyze boolean NOT NULL DEFAULT false,
    read_result boolean NOT NULL DEFAULT false,
    view_dashboard boolean NOT NULL DEFAULT false,
    edit_dashboard boolean NOT NULL DEFAULT false,
    policy_revision uuid NOT NULL DEFAULT gen_random_uuid(),
    PRIMARY KEY (tenant_id,principal_id),
    FOREIGN KEY (tenant_id,principal_id) REFERENCES kestrel.principals,
    CHECK (NOT edit_dashboard OR view_dashboard)
);
ALTER TABLE kestrel.entitlements ENABLE ROW LEVEL SECURITY;
CREATE POLICY active_binding ON kestrel.entitlements USING (
    EXISTS (SELECT FROM kestrel.principals p WHERE p.tenant_id=entitlements.tenant_id
            AND p.principal_id=entitlements.principal_id)
);
CREATE FUNCTION kestrel.bump_revision() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog AS $$
BEGIN
    NEW.policy_revision := gen_random_uuid();
    RETURN NEW;
END $$;
CREATE TRIGGER bump_revision BEFORE INSERT OR UPDATE ON kestrel.entitlements
    FOR EACH ROW EXECUTE FUNCTION kestrel.bump_revision();
CREATE FUNCTION kestrel.invalidate_binding() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog AS $$
BEGIN
    UPDATE kestrel.entitlements SET policy_revision=gen_random_uuid()
        WHERE tenant_id=OLD.tenant_id AND principal_id=OLD.principal_id;
    RETURN NEW;
END $$;
CREATE TRIGGER invalidate_binding AFTER UPDATE OF subject,issuer,disabled_at ON kestrel.principals
    FOR EACH ROW EXECUTE FUNCTION kestrel.invalidate_binding();
REVOKE ALL ON FUNCTION kestrel.invalidate_binding() FROM PUBLIC;
CREATE INDEX subject_lookup ON kestrel.principals (issuer,subject) WHERE disabled_at IS NULL;

-- These two narrow definer calls locate one authenticated subject and lock its active grants.
-- They expose neither private rows nor an account list. Ambiguous memberships fail closed.
CREATE FUNCTION kestrel.local_subject(p_issuer text,p_subject text)
RETURNS TABLE (tenant_id uuid, principal_id uuid) LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog AS $$
    WITH matches AS MATERIALIZED (
        SELECT p.tenant_id,p.principal_id FROM kestrel.principals p
        WHERE p.issuer=p_issuer AND p.subject=p_subject AND p.disabled_at IS NULL LIMIT 2
    )
    SELECT * FROM matches WHERE (SELECT count(*) FROM matches)=1
$$;
CREATE FUNCTION kestrel.current_grants()
RETURNS TABLE (role_name text, scope_ref text, policy_revision text,
               can_analyze boolean, read_result boolean, view_dashboard boolean, edit_dashboard boolean)
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
    SELECT e.role_name,e.scope_ref,e.policy_revision::text,
           e.can_analyze,e.read_result,e.view_dashboard,e.edit_dashboard
    FROM kestrel.principals p JOIN kestrel.entitlements e USING (tenant_id,principal_id)
    WHERE p.tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
      AND p.principal_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
      AND p.disabled_at IS NULL FOR SHARE OF p,e
$$;
REVOKE ALL ON FUNCTION kestrel.bump_revision(), kestrel.local_subject(text,text),
    kestrel.current_grants() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kestrel.local_subject(text,text) TO k_api;
GRANT EXECUTE ON FUNCTION kestrel.current_grants() TO k_api, k_worker;
COMMIT;
