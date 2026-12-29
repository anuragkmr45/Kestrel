-- K28 QA only. One operator-bound pair. Read the original receipts, never rank on the second year.
BEGIN;
SET LOCAL statement_timeout='3s';
SET LOCAL lock_timeout='1s';
SET LOCAL ROLE k_warehouse_owner;
SET LOCAL search_path=pg_catalog;
REVOKE SELECT ON bi_fixture.sales FROM k_bi_reader;
ALTER VIEW bi_fixture.sales RENAME TO baseline_sales;
CREATE TABLE bi_fixture.retained (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    ranked uuid NOT NULL,
    fixed uuid NOT NULL CHECK(fixed<>ranked),
    ranked_plan jsonb NOT NULL,
    fixed_plan jsonb NOT NULL
);
INSERT INTO bi_fixture.retained(ranked,fixed,ranked_plan,fixed_plan)
    VALUES (:'ranked'::uuid,:'fixed'::uuid,:'ranked_plan'::jsonb,:'fixed_plan'::jsonb);
ALTER TABLE bi_fixture.retained ENABLE ROW LEVEL SECURITY;
ALTER TABLE bi_fixture.retained FORCE ROW LEVEL SECURITY;
CREATE POLICY fixture_only ON bi_fixture.retained FOR SELECT TO k_warehouse_owner
    USING(session_user='k_bi_reader');
CREATE VIEW bi_fixture.sales WITH (security_barrier=true) AS
  SELECT n+1 AS rank_order,r.payload->n->>0 AS product_id,
         (r.payload->n->>1)::numeric(18,2) AS inr_2025,(f.payload->n->>1)::numeric(18,2) AS inr_2024
  FROM bi_fixture.retained d
  JOIN kestrel_jobs.receipts r ON r.tenant_id='10000000-0000-4000-8000-000000000001'
     AND r.result_id=d.ranked AND r.principal_id='30000000-0000-4000-8000-000000000001'
     AND r.scope_ref='india:v1'
  JOIN kestrel_jobs.receipts f ON (f.tenant_id,f.result_id)=(r.tenant_id,d.fixed)
     AND (f.principal_id,f.scope_ref)=(r.principal_id,r.scope_ref)
  JOIN bi_fixture.projection p ON p.report_year=2025 AND p.scope_version::text=r.request->>'scope_version'
     AND p.snapshot_id::text=r.request#>>'{plan,snapshot}'
  JOIN sales_source.scope_versions v ON (v.tenant_id,v.principal_id,v.scope_version)=(r.tenant_id,r.principal_id,p.scope_version)
  JOIN sales_source.snapshots s ON (s.tenant_id,s.snapshot_id)=(r.tenant_id,p.snapshot_id)
  CROSS JOIN generate_series(0,4) n
  WHERE r.request->'plan'=d.ranked_plan AND f.request->'plan'=d.fixed_plan
    AND f.request#>>'{plan,cohort}'=r.result_id::text
    AND r.request->>'policy_revision'=f.request->>'policy_revision'
    AND r.request->>'as_of'=f.request->>'as_of'
    AND r.request->>'scope_version'=f.request->>'scope_version'
    AND r.status='ready' AND f.status='ready'
    AND r.revoked_at IS NULL AND f.revoked_at IS NULL AND s.revoked_at IS NULL
    AND least(s.expires_at,p.valid_until,r.expires_at,f.expires_at)>statement_timestamp()
    AND jsonb_array_length(r.payload)=5 AND jsonb_array_length(f.payload)=5
    AND NOT EXISTS (SELECT FROM generate_series(0,4) i WHERE (r.payload->i->>0) IS DISTINCT FROM (f.payload->i->>0));
GRANT SELECT ON bi_fixture.sales TO k_bi_reader;
COMMIT;
