-- Synthetic identifiers only. Load once, as the test source owner.
BEGIN;
SET LOCAL search_path = sales_source, pg_catalog;
INSERT INTO snapshots (tenant_id, snapshot_id, captured_at, expires_at)
SELECT '10000000-0000-4000-8000-000000000001', id, at_time,
       at_time + coalesce(nullif(current_setting('kestrel.synthetic_snapshot_hours',true),''), '336')::int
                 * interval '1 hour'
FROM (VALUES
    ('20000000-0000-4000-8000-000000000001'::uuid, now() - interval '24 hours'),
    ('20000000-0000-4000-8000-000000000002'::uuid, now() - interval '1 hour')
) AS x(id, at_time);

INSERT INTO grants (tenant_id, principal_id, scope_ref, country)
SELECT '10000000-0000-4000-8000-000000000001', actor, scope, market
FROM (VALUES
    ('30000000-0000-4000-8000-000000000001'::uuid, 'india:v1', 'India'),
    ('30000000-0000-4000-8000-000000000002'::uuid, 'regional:v1', 'India'),
    ('30000000-0000-4000-8000-000000000002'::uuid, 'regional:v1', 'Germany'),
    ('30000000-0000-4000-8000-000000000003'::uuid, 'viewer:v1', 'India')
) AS x(actor, scope, market);

-- The first second of the reporting month is in the previous UTC month.
INSERT INTO lines (tenant_id, snapshot_id, line_id, country, product_id, invoiced_at, gross, currency)
SELECT tenant_id, snapshot_id, n, market, product, at_time, amount, 'INR'
FROM snapshots CROSS JOIN (VALUES
    (1, 'India', 'A', '2025-02-28T18:30:00Z'::timestamptz, 105),
    (2, 'India', 'B', '2025-03-02T00:00:00Z', 80),
    (3, 'India', 'C', '2025-03-03T00:00:00Z', 70),
    (4, 'India', 'D', '2025-03-04T00:00:00Z', 60),
    (5, 'India', 'E', '2025-03-05T00:00:00Z', 50),
    (6, 'India', 'F', '2025-03-06T00:00:00Z', 50),
    (7, 'India', 'A', '2024-12-31T18:30:00Z', 0),
    (8, 'India', 'A', '2023-12-31T18:30:00Z', 50),
    (9, 'India', 'B', '2024-01-02T00:00:00Z', 60),
    (10, 'India', 'C', '2024-01-03T00:00:00Z', 40),
    (11, 'India', 'D', '2024-01-04T00:00:00Z', 20),
    (12, 'India', 'E', '2024-01-05T00:00:00Z', 10),
    (13, 'India', 'F', '2024-01-06T00:00:00Z', 100),
    (14, 'Germany', 'G', '2025-03-01T00:00:00Z', 999)
) AS x(n, market, product, at_time, amount);

INSERT INTO adjustments
SELECT tenant_id, snapshot_id, n, 1, kind, amount, eligible, recorded_at
FROM snapshots CROSS JOIN (VALUES
    (1, 'discount', 2, true, '2025-03-01T01:00:00Z'::timestamptz),
    (2, 'discount', 3, true, '2025-03-01T02:00:00Z'),
    (3, 'refund', 6, true, '2025-03-02T00:00:00Z'),
    (4, 'refund', 4, true, '2025-03-03T00:00:00Z'),
    (5, 'refund', 17, false, '2025-03-04T00:00:00Z'),
    (6, 'refund', 5, true, now() - interval '12 hours')
) AS x(n, kind, amount, eligible, recorded_at)
WHERE recorded_at <= captured_at;
COMMIT;
