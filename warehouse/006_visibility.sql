-- Invalidate derived totals when product or market entitlements change, even if restored.
BEGIN;
CREATE TABLE sales_source.scope_versions (
    tenant_id uuid NOT NULL,
    principal_id uuid NOT NULL,
    scope_version uuid NOT NULL DEFAULT gen_random_uuid(),
    PRIMARY KEY (tenant_id,principal_id)
);
INSERT INTO sales_source.scope_versions(tenant_id,principal_id)
    SELECT DISTINCT tenant_id,principal_id FROM sales_source.grants;
CREATE FUNCTION sales_source.invalidate_sales_scope() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        UPDATE sales_source.scope_versions SET scope_version=gen_random_uuid()
          WHERE tenant_id=OLD.tenant_id AND principal_id=OLD.principal_id;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        INSERT INTO sales_source.scope_versions(tenant_id,principal_id)
          VALUES (NEW.tenant_id,NEW.principal_id)
          ON CONFLICT(tenant_id,principal_id) DO UPDATE SET scope_version=gen_random_uuid();
    END IF;
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION sales_source.invalidate_sales_scope() FROM PUBLIC;
CREATE TRIGGER changed_markets AFTER INSERT OR UPDATE OR DELETE ON sales_source.grants
    FOR EACH ROW EXECUTE FUNCTION sales_source.invalidate_sales_scope();
CREATE TRIGGER changed_members AFTER INSERT OR UPDATE OR DELETE ON sales_source.withdrawals
    FOR EACH ROW EXECUTE FUNCTION sales_source.invalidate_sales_scope();
CREATE VIEW certified.scope_versions WITH (security_barrier=true) AS
    SELECT a.snapshot_id,a.country,a.captured_at,a.expires_at,v.scope_version
      FROM certified.available_markets a JOIN sales_source.scope_versions v USING(tenant_id)
      WHERE v.principal_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid;
GRANT SELECT ON certified.scope_versions TO k_reader,k_executor;
COMMIT;
