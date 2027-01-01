-- Only in the disposable K28 cluster, after K27 provisioning.
SET LOCAL ROLE k_warehouse_owner;
REVOKE SELECT ON bi_fixture.sales FROM k_bi_reader;
ALTER VIEW bi_fixture.sales RENAME TO baseline_sales;
CREATE TABLE bi_fixture.members (
    rank_order smallint PRIMARY KEY CHECK(rank_order BETWEEN 1 AND 5),
    product_id text UNIQUE NOT NULL CHECK(product_id ~ '^[A-F]$'),
    inr_2025 numeric(18,2) NOT NULL,
    inr_2024 numeric(18,2) NOT NULL,
    expires_at timestamptz NOT NULL
);
ALTER TABLE bi_fixture.members ENABLE ROW LEVEL SECURITY;
ALTER TABLE bi_fixture.members FORCE ROW LEVEL SECURITY;
CREATE POLICY populate ON bi_fixture.members FOR INSERT TO k_warehouse_owner
    WITH CHECK (session_user <> 'k_bi_reader');
CREATE POLICY read_members ON bi_fixture.members FOR SELECT TO k_warehouse_owner
    USING (session_user='k_bi_reader' AND statement_timestamp()<expires_at);
CREATE VIEW bi_fixture.sales WITH (security_barrier=true) AS
    SELECT m.product_id,m.inr_2025,m.inr_2024,m.rank_order
    FROM bi_fixture.members m
    CROSS JOIN bi_fixture.projection p
    JOIN sales_source.scope_versions v ON v.scope_version=p.scope_version
    JOIN sales_source.snapshots s ON s.snapshot_id=p.snapshot_id AND s.tenant_id=v.tenant_id
    WHERE v.tenant_id='10000000-0000-4000-8000-000000000001'
      AND v.principal_id='30000000-0000-4000-8000-000000000001'
      AND s.revoked_at IS NULL AND s.expires_at > statement_timestamp();
GRANT SELECT ON bi_fixture.sales TO k_bi_reader;
