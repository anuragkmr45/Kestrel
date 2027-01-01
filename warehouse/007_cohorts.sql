-- K15. The committed ranked result is the ordered cohort. No second membership write.
BEGIN;
CREATE VIEW certified.authorized_members WITH (security_barrier=true,security_invoker=true) AS
SELECT r.result_id AS cohort_id, v.snapshot_id, v.country, r.expires_at,
       r.request->>'policy_revision' AS policy_revision, v.scope_version,
       m.member_rank, (m.item->>0) COLLATE "C" AS product_id
FROM kestrel_jobs.receipts r
JOIN certified.scope_versions v
  ON v.snapshot_id::text = r.request#>>'{plan,snapshot}'
 AND v.country = r.request#>>'{plan,country}'
 AND v.scope_version::text = r.request->>'scope_version'
CROSS JOIN LATERAL jsonb_array_elements(r.payload) WITH ORDINALITY AS m(item,member_rank)
WHERE r.status='ready' AND r.revoked_at IS NULL AND r.expires_at>statement_timestamp()
  AND r.expires_at<=v.expires_at AND r.request#>>'{plan,population}'='rank'
  AND r.request#>>'{plan,metric}'='net_revenue' AND r.request#>>'{plan,revision}'='5'
  AND r.request#>>'{plan,currency}'='INR'
  AND r.request#>>'{plan,top_n}' ~ '^([1-9][0-9]?|100)$'
  AND jsonb_array_length(r.payload) <= CASE WHEN r.request#>>'{plan,top_n}' ~ '^[0-9]{1,3}$'
       THEN (r.request#>>'{plan,top_n}')::integer ELSE 0 END
  AND NOT EXISTS (
      SELECT 1 FROM jsonb_array_elements(r.payload) p(item)
      WHERE jsonb_typeof(p.item->0) IS DISTINCT FROM 'string'
         OR length(p.item->>0) NOT BETWEEN 1 AND 128
  )
  AND jsonb_array_length(r.payload) = (
      SELECT count(DISTINCT (x.item->>0) COLLATE "C") FROM jsonb_array_elements(r.payload) x(item)
  );
GRANT SELECT ON certified.authorized_members TO k_executor;
COMMIT;
