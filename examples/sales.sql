-- Kestrel sales acceptance fixture. Run in a disposable PostgreSQL 17 database.
-- Every table is temporary. No production objects or warehouse connection needed.
BEGIN;
SET LOCAL search_path = pg_temp, pg_catalog;
CREATE TEMP TABLE annual (
    country text NOT NULL,
    product_id text NOT NULL,
    amount_2025 numeric(18,2) NOT NULL,
    amount_2024 numeric(18,2) NOT NULL,
    PRIMARY KEY (country, product_id)
);
INSERT INTO annual VALUES
    ('India','A',90,50), ('India','B',80,60), ('India','C',70,40),
    ('India','D',60,20), ('India','E',50,10), ('India','F',50,100),
    ('Germany','G',999,99);

-- Materialize a synthetic certified view for a principal with India access.
-- The live warehouse uses its own identity and policies, never an LLM-provided predicate.
CREATE TEMP TABLE allowed_annual AS
SELECT * FROM annual WHERE country = 'India';

-- T3 saves membership at the source snapshot. Stable IDs break the E/F tie.
CREATE TEMP TABLE r3 AS
SELECT product_id, amount_2025, row_number() OVER (
    ORDER BY amount_2025 DESC, product_id COLLATE "C"
) AS member_rank
FROM allowed_annual
ORDER BY member_rank LIMIT 5;
ALTER TABLE r3 ADD PRIMARY KEY (product_id);

-- T4 preserves identity and order even when a later period has no matching row.
CREATE TEMP VIEW r4 AS
SELECT c.member_rank, c.product_id, c.amount_2025, y.amount_2024
FROM r3 c LEFT JOIN allowed_annual y USING (product_id);

-- T2 uses a separate monthly fixture. A missing observation stays NULL.
CREATE TEMP TABLE monthly (period date PRIMARY KEY, value numeric(18,2) NOT NULL);
INSERT INTO monthly VALUES ('2024-01-01',280), ('2025-01-01',0), ('2025-03-01',400);
CREATE TEMP VIEW monthly_comparison AS
SELECT d::date AS month_start, this_year.value AS current_amount, prior.value AS prior_amount,
       (this_year.value - prior.value) / nullif(prior.value,0) AS growth
FROM generate_series(timestamp '2025-01-01',timestamp '2025-12-01',interval '1 month') d
LEFT JOIN monthly this_year ON this_year.period = d::date
LEFT JOIN monthly prior ON prior.period = (d - interval '1 year')::date;

-- Metric grain regression. Fold both many-side inputs before joining by order.
CREATE TEMP VIEW net AS
WITH lines(order_id, value) AS (VALUES (1,60),(1,40)),
     refunds(order_id, value) AS (VALUES (1,10),(1,5)),
     sales AS (SELECT order_id,sum(value) AS invoiced FROM lines GROUP BY order_id),
     credits AS (SELECT order_id,sum(value) AS refunded FROM refunds GROUP BY order_id)
SELECT sum(invoiced - coalesce(refunded,0)) AS amount
FROM sales LEFT JOIN credits USING (order_id);

DO $$
BEGIN
    IF (SELECT sum(amount_2025) FROM allowed_annual) IS DISTINCT FROM 400 THEN
        RAISE EXCEPTION 'T1 expected India 400';
    END IF;
    IF (SELECT count(*) FROM monthly_comparison) <> 12
        OR (SELECT current_amount FROM monthly_comparison WHERE month_start = '2025-01-01') IS DISTINCT FROM 0
        OR (SELECT current_amount FROM monthly_comparison WHERE month_start = '2025-02-01') IS NOT NULL THEN
        RAISE EXCEPTION 'T2 zero, missing or alignment error';
    END IF;
    IF EXISTS (
        SELECT FROM monthly_comparison
        WHERE current_amount IS DISTINCT FROM CASE month_start
            WHEN date '2025-01-01' THEN 0 WHEN date '2025-03-01' THEN 400 END
           OR prior_amount IS DISTINCT FROM CASE WHEN month_start=date '2025-01-01' THEN 280 END
           OR growth IS DISTINCT FROM CASE WHEN month_start=date '2025-01-01' THEN -1 END
    ) OR (SELECT array_agg(month_start ORDER BY month_start) FROM monthly_comparison)
        IS DISTINCT FROM ARRAY(SELECT d::date FROM generate_series(
            timestamp '2025-01-01',timestamp '2025-12-01',interval '1 month') d) THEN
        RAISE EXCEPTION 'T2 monthly current, prior or growth mismatch';
    END IF;
    IF (SELECT array_agg(product_id ORDER BY member_rank) FROM r3)
        IS DISTINCT FROM ARRAY['A','B','C','D','E']
        OR (SELECT sum(amount_2025) FROM r3) IS DISTINCT FROM 350 THEN
        RAISE EXCEPTION 'T3 ranking or tie policy error';
    END IF;
    IF (SELECT array_agg(amount_2024 ORDER BY member_rank) FROM r4)
         IS DISTINCT FROM ARRAY[50,60,40,20,10]::numeric[]
       OR (SELECT array_agg(amount_2025 ORDER BY member_rank) FROM r3)
         IS DISTINCT FROM ARRAY[90,80,70,60,50]::numeric[]
       OR (SELECT sum(amount_2024) FROM r4) IS DISTINCT FROM 180
        OR (SELECT sum(amount_2024) FROM (
            SELECT amount_2024 FROM allowed_annual ORDER BY amount_2024 DESC LIMIT 5
        ) ranked) IS DISTINCT FROM 270 THEN
        RAISE EXCEPTION 'T4 preserved cohort or fresh ranking mismatch';
    END IF;
    IF (SELECT amount FROM net) IS DISTINCT FROM 85 THEN
        RAISE EXCEPTION 'Fan-out regression';
    END IF;
END $$;

SELECT product_id, amount_2024 FROM r4 ORDER BY member_rank;
UPDATE allowed_annual SET amount_2025 = 150 WHERE product_id = 'F';
DO $$
BEGIN
    IF EXISTS (SELECT FROM r4 WHERE product_id = 'F')
        OR (SELECT product_id FROM allowed_annual ORDER BY amount_2025 DESC LIMIT 1) <> 'F' THEN
        RAISE EXCEPTION 'A refresh silently changed the fixed cohort';
    END IF;
END $$;
ROLLBACK;
