-- Synthetic-only D02 definition. The installer enforces R01 before creating any relation.
BEGIN;
CREATE SCHEMA certified;
REVOKE ALL ON SCHEMA certified FROM PUBLIC;
SET LOCAL search_path = pg_catalog;

-- Revocation applies to all snapshots. No reader has access to the exclusion list.
CREATE TABLE sales_source.withdrawals (
    tenant_id uuid NOT NULL,
    principal_id uuid NOT NULL,
    country text NOT NULL,
    product_id text COLLATE "C" NOT NULL,
    PRIMARY KEY (tenant_id, principal_id, country, product_id)
);

-- Distinguish authorization from the existence of facts in a requested period.
CREATE VIEW certified.available_markets WITH (security_barrier=true) AS
SELECT s.tenant_id, s.snapshot_id, g.country, s.captured_at, s.expires_at
FROM sales_source.snapshots s JOIN sales_source.grants g USING (tenant_id)
WHERE s.tenant_id = nullif(current_setting('kestrel.tenant_id',true),'')::uuid
  AND g.principal_id = nullif(current_setting('kestrel.principal_id',true),'')::uuid
  AND g.scope_ref = nullif(current_setting('kestrel.scope_ref',true),'')
  AND g.revoked_at IS NULL AND s.revoked_at IS NULL
  AND s.captured_at <= statement_timestamp() AND s.expires_at > statement_timestamp();

-- Owner builds the immutable synthetic grain in the database. No fact rows enter Python.
CREATE TABLE sales_source.daily (
    tenant_id uuid NOT NULL,
    snapshot_id uuid NOT NULL,
    country text NOT NULL,
    product_id text COLLATE "C" NOT NULL,
    business_day date NOT NULL,
    currency text NOT NULL CHECK (currency='INR'),
    net_amount numeric NOT NULL,
    PRIMARY KEY (tenant_id, snapshot_id, country, product_id, business_day),
    FOREIGN KEY (tenant_id, snapshot_id) REFERENCES sales_source.snapshots
);
INSERT INTO sales_source.daily
WITH adjustment AS (
    SELECT tenant_id, snapshot_id, line_id,
           sum(amount) FILTER (WHERE kind='discount' OR (kind='refund' AND eligible)) AS deductions
    FROM sales_source.adjustments JOIN sales_source.snapshots USING (tenant_id,snapshot_id)
    WHERE recorded_at <= captured_at
    GROUP BY tenant_id,snapshot_id,line_id
)
SELECT l.tenant_id,l.snapshot_id,l.country,l.product_id,l.business_day,l.currency,
       sum(l.gross - coalesce(a.deductions,0))
FROM sales_source.lines l JOIN sales_source.snapshots s USING (tenant_id,snapshot_id)
LEFT JOIN adjustment a USING (tenant_id,snapshot_id,line_id)
WHERE l.invoiced_at <= s.captured_at
GROUP BY l.tenant_id,l.snapshot_id,l.country,l.product_id,l.business_day,l.currency;
CREATE INDEX daily_by_range ON sales_source.daily (tenant_id,snapshot_id,country,business_day)
    INCLUDE (product_id,net_amount,currency);
ANALYZE sales_source.daily;

CREATE VIEW certified.daily_sales WITH (security_barrier=true) AS
SELECT d.tenant_id,d.snapshot_id,d.country,d.product_id,d.business_day,d.currency,d.net_amount
FROM sales_source.daily d
JOIN certified.available_markets m USING (tenant_id,snapshot_id,country)
WHERE NOT EXISTS (
    SELECT 1 FROM sales_source.withdrawals w
    WHERE w.tenant_id=d.tenant_id AND w.country=d.country AND w.product_id=d.product_id
      AND w.principal_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
);
COMMENT ON VIEW certified.daily_sales IS 'Synthetic only. D02 net_revenue@5 in INR, Asia/Kolkata invoice day.';
GRANT USAGE ON SCHEMA certified TO k_reader,k_executor;
GRANT SELECT ON certified.available_markets,certified.daily_sales TO k_reader,k_executor;
COMMIT;
