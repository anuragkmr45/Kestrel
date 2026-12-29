-- K27 operator-only data in an isolated synthetic cluster. No membership in application roles.
BEGIN;
SET LOCAL ROLE k_warehouse_owner;
SET LOCAL kestrel.tenant_id = '10000000-0000-4000-8000-000000000001';
SET LOCAL kestrel.principal_id = '30000000-0000-4000-8000-000000000001';
SET LOCAL kestrel.scope_ref = 'india:v1';
CREATE SCHEMA bi_fixture;
REVOKE ALL ON SCHEMA bi_fixture FROM PUBLIC;
CREATE TABLE bi_fixture.projection (
    report_year integer PRIMARY KEY CHECK (report_year IN (2024, 2025)),
    inr numeric NOT NULL,
    scope_version uuid NOT NULL,
    snapshot_id uuid NOT NULL,
    valid_until timestamptz NOT NULL
);
INSERT INTO bi_fixture.projection
    SELECT 2025, sum(d.net_amount), v.scope_version, v.snapshot_id,
           least(v.expires_at, statement_timestamp() + interval '15 minutes')
    FROM certified.daily_sales d JOIN certified.scope_versions v USING (snapshot_id, country)
    WHERE d.snapshot_id = '20000000-0000-4000-8000-000000000001'
      AND d.country='India' AND d.currency='INR'
      AND d.business_day >= date '2025-01-01' AND d.business_day < date '2026-01-01'
    GROUP BY v.scope_version, v.snapshot_id, v.expires_at;
ALTER TABLE bi_fixture.projection ENABLE ROW LEVEL SECURITY;
ALTER TABLE bi_fixture.projection FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON bi_fixture.projection FOR SELECT TO k_warehouse_owner
    USING (session_user = 'k_bi_reader' AND valid_until > statement_timestamp());
-- The reader cannot redirect the fixture to another principal with a session setting.
CREATE VIEW bi_fixture.sales WITH (security_barrier = true) AS
    SELECT p.report_year, p.inr FROM bi_fixture.projection p
    JOIN sales_source.scope_versions v ON v.scope_version=p.scope_version
    JOIN sales_source.snapshots s ON s.snapshot_id=p.snapshot_id AND s.tenant_id=v.tenant_id
    WHERE v.tenant_id='10000000-0000-4000-8000-000000000001'
      AND v.principal_id='30000000-0000-4000-8000-000000000001'
      AND s.revoked_at IS NULL AND s.expires_at > statement_timestamp();
GRANT USAGE ON SCHEMA bi_fixture TO k_bi_reader;
GRANT SELECT ON bi_fixture.sales TO k_bi_reader;
COMMIT;
