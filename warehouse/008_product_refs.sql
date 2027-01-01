-- Synthetic D02 product dictionary, independent of the requested reporting period.
-- Populate a snapshot in the warehouse before exposing it. No application-side list.
BEGIN;
SET LOCAL search_path=pg_catalog;
CREATE TABLE sales_source.products (
    tenant_id uuid NOT NULL,
    snapshot_id uuid NOT NULL,
    country text NOT NULL,
    product_id text COLLATE "C" NOT NULL,
    PRIMARY KEY (tenant_id, snapshot_id, country, product_id),
    FOREIGN KEY (tenant_id, snapshot_id) REFERENCES sales_source.snapshots
);
INSERT INTO sales_source.products
    SELECT DISTINCT tenant_id,snapshot_id,country,product_id FROM sales_source.daily;

CREATE VIEW certified.available_products WITH (security_barrier=true) AS
SELECT p.snapshot_id,p.country,p.product_id
FROM sales_source.products p
JOIN certified.available_markets m USING (tenant_id,snapshot_id,country)
WHERE NOT EXISTS (
    SELECT FROM sales_source.withdrawals w
    WHERE w.tenant_id=p.tenant_id AND w.country=p.country AND w.product_id=p.product_id
      AND w.principal_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
);
GRANT SELECT ON certified.available_products TO k_executor;
COMMIT;
