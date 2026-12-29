-- K20 / K25. A reader may validate a saved reference without receiving catalogue SELECT.
-- Tenant, principal, scope and current grants are never supplied by the caller.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;
CREATE FUNCTION kestrel.sales_evidence(p_release uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
    WITH subject AS (
        SELECT e.tenant_id,e.scope_ref,e.scope_ref='regional:v1' AS regional
        FROM kestrel.principals p JOIN kestrel.entitlements e USING(tenant_id,principal_id)
        WHERE p.tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
          AND p.principal_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
          AND p.disabled_at IS NULL AND e.role_name='business_analyst' AND e.read_result
          AND e.scope_ref IN ('india:v1','regional:v1')
          AND e.scope_ref=current_setting('kestrel.scope_ref',true)
          AND e.policy_revision::text=current_setting('kestrel.policy_revision',true)
    ), expected AS (
        SELECT r.tenant_id, r.catalogue_id, s.scope_ref, r.source_revision,
           CASE WHEN regional THEN 'regional_net_revenue' ELSE 'net_revenue' END AS metric,
           CASE WHEN regional THEN 'regional_sales' ELSE 'certified.daily_sales' END AS dataset,
           CASE WHEN regional THEN 'regional_product' ELSE 'product_id' END AS product,
           CASE WHEN regional THEN 'regional_day' ELSE 'business_day' END AS day
        FROM subject s JOIN kestrel.catalogue_releases r USING(tenant_id)
        -- Legacy unpinned history requires a complete active definition.
        WHERE (r.catalogue_id=p_release OR p_release IS NULL AND r.status='active')
          AND r.domain='sales'
          AND (r.source_revision='synthetic-sales-v2' AND r.status IN ('active','retired')
               OR r.source_revision='synthetic-sales-v1' AND r.status='retired' AND NOT regional)
    ), nodes AS MATERIALIZED (
        SELECT i.item_id, i.item_key, i.catalogue_id, i.tenant_id, i.kind
        FROM expected x JOIN kestrel.catalogue_items i USING(tenant_id,catalogue_id)
        WHERE i.access_key=x.scope_ref AND i.revoked_at IS NULL
          AND ((i.kind='metric' AND i.item_key=x.metric AND i.revision=5
                AND (x.source_revision='synthetic-sales-v1' AND i.definition='{}'
                 OR x.source_revision='synthetic-sales-v2' AND i.definition='{
                   "id":"net_revenue@5","dataset":"certified.daily_sales","currency":"INR",
                   "timezone":"Asia/Kolkata","calendar":"gregorian","data_class":"synthetic_only",
                   "grain":["snapshot_id","country","business_day","product_id"],
                   "late_refund":"original_business_day_new_snapshot"}'))
            OR (i.kind='dataset' AND i.item_key=x.dataset AND i.revision=1 AND i.definition='{}')
            OR (i.kind='column' AND i.item_key IN (x.product,x.day) AND i.revision=1 AND i.definition='{}'))
        LIMIT 4
    )
    SELECT count(*)=3 FROM nodes a
        JOIN kestrel.catalogue_links l
          ON (l.tenant_id,l.catalogue_id,l.source_id)=(a.tenant_id,a.catalogue_id,a.item_id)
        JOIN nodes b
          ON (l.tenant_id,l.catalogue_id,l.target_id)=(b.tenant_id,b.catalogue_id,b.item_id)
        WHERE l.rule='{}' AND
           (a.kind='metric' AND b.kind='dataset' AND l.relation='requires'
            OR a.kind='dataset' AND b.kind='column' AND l.relation='contains')
$$;
REVOKE ALL ON FUNCTION kestrel.sales_evidence(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kestrel.sales_evidence(uuid) TO k_worker,k_api;
COMMIT;
