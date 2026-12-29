-- Certified net_revenue@5. One ordered group of up to 100 unique products.
SELECT c.product_id, SUM(s.net_amount) AS net_revenue
FROM certified.authorized_members AS c
LEFT JOIN certified.daily_sales AS s
  ON s.product_id = c.product_id
 AND s.snapshot_id = %(snapshot_id)s::uuid
 AND s.country = %(country)s::text
 AND s.business_day >= %(start)s::date
 AND s.business_day < %(end_exclusive)s::date
 AND s.currency = %(currency)s::text
WHERE c.cohort_id = %(cohort_id)s::uuid
GROUP BY c.member_rank, c.product_id
ORDER BY c.member_rank
