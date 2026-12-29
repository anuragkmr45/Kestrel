-- K02 test source. Install as a non-runtime owner in a disposable warehouse.
BEGIN;
CREATE SCHEMA sales_source;
REVOKE ALL ON SCHEMA sales_source FROM PUBLIC;
SET LOCAL search_path = pg_catalog, sales_source;

CREATE TABLE sales_source.snapshots (
    tenant_id uuid NOT NULL,
    snapshot_id uuid NOT NULL,
    captured_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    PRIMARY KEY (tenant_id, snapshot_id),
    CHECK (expires_at > captured_at AND expires_at <= captured_at + interval '336 hours')
);

CREATE TABLE sales_source.grants (
    tenant_id uuid NOT NULL,
    principal_id uuid NOT NULL,
    scope_ref text NOT NULL CHECK (length(scope_ref) BETWEEN 1 AND 256),
    country text NOT NULL,
    revoked_at timestamptz,
    PRIMARY KEY (tenant_id, principal_id, scope_ref, country)
);

CREATE TABLE sales_source.lines (
    tenant_id uuid NOT NULL,
    snapshot_id uuid NOT NULL,
    line_id bigint NOT NULL,
    country text NOT NULL,
    product_id text COLLATE "C" NOT NULL CHECK (length(product_id) BETWEEN 1 AND 128),
    invoiced_at timestamptz NOT NULL,
    business_day date GENERATED ALWAYS AS ((invoiced_at AT TIME ZONE 'Asia/Kolkata')::date) STORED,
    gross numeric(18,2) NOT NULL CHECK (gross >= 0 AND gross <> 'NaN'),
    currency text NOT NULL CHECK (currency = 'INR'),
    PRIMARY KEY (tenant_id, snapshot_id, line_id),
    FOREIGN KEY (tenant_id, snapshot_id) REFERENCES sales_source.snapshots
);
CREATE INDEX lines_by_member ON sales_source.lines
    (tenant_id, snapshot_id, country, product_id, business_day);

-- Each adjustment must already identify its line in the same tenant and snapshot.
CREATE TABLE sales_source.adjustments (
    tenant_id uuid NOT NULL,
    snapshot_id uuid NOT NULL,
    adjustment_id bigint NOT NULL,
    line_id bigint NOT NULL,
    kind text NOT NULL CHECK (kind IN ('discount', 'refund')),
    amount numeric(18,2) NOT NULL CHECK (amount >= 0 AND amount <> 'NaN'),
    eligible boolean NOT NULL,
    recorded_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, snapshot_id, adjustment_id),
    FOREIGN KEY (tenant_id, snapshot_id, line_id) REFERENCES sales_source.lines,
    CHECK (kind = 'refund' OR eligible)
);
CREATE INDEX adjustments_by_line ON sales_source.adjustments (tenant_id, snapshot_id, line_id);

-- The only discovery grant is SELECT on this projection. Raw tables are owner-only.
CREATE VIEW sales_source.visible_lines WITH (security_barrier = true) AS
SELECT l.tenant_id, l.snapshot_id, l.line_id, l.country, l.product_id, l.business_day,
       l.gross, l.currency, s.captured_at, s.expires_at,
       coalesce(a.discounts, 0) AS discounts, coalesce(a.refunds, 0) AS refunds
FROM sales_source.lines l
JOIN sales_source.snapshots s USING (tenant_id, snapshot_id)
JOIN sales_source.grants g ON g.tenant_id = l.tenant_id AND g.country = l.country
LEFT JOIN LATERAL (
    SELECT sum(x.amount) FILTER (WHERE kind = 'discount') AS discounts,
           sum(x.amount) FILTER (WHERE kind = 'refund' AND eligible) AS refunds
    FROM sales_source.adjustments x
    WHERE (x.tenant_id,x.snapshot_id,x.line_id) = (l.tenant_id,l.snapshot_id,l.line_id)
      AND x.recorded_at <= s.captured_at
) a ON true
WHERE l.tenant_id = nullif(current_setting('kestrel.tenant_id',true), '')::uuid
  AND g.principal_id = nullif(current_setting('kestrel.principal_id',true), '')::uuid
  AND g.scope_ref = nullif(current_setting('kestrel.scope_ref',true), '')
  AND g.revoked_at IS NULL AND s.revoked_at IS NULL
  AND s.captured_at <= statement_timestamp() AND s.expires_at > statement_timestamp()
  AND l.invoiced_at <= s.captured_at;
COMMIT;
