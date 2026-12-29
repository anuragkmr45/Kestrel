-- K34. The adapter may confirm the exact active release for an issue.
-- The API still cannot enumerate catalogue items or read their definitions.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;
CREATE FUNCTION kestrel.current_sales_evidence(p_release uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
    SELECT EXISTS (
        SELECT FROM kestrel.catalogue_releases r
        WHERE r.tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
          AND r.catalogue_id=p_release AND r.status='active'
          AND r.domain='sales' AND r.source_revision='synthetic-sales-v2'
          AND kestrel.sales_evidence(r.catalogue_id)
    )
$$;
REVOKE ALL ON FUNCTION kestrel.current_sales_evidence(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kestrel.current_sales_evidence(uuid) TO k_api;
COMMIT;
