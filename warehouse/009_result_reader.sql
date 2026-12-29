-- The API can page scoped result receipts. Only the worker may materialize a result.
BEGIN;
GRANT USAGE ON SCHEMA certified, kestrel_jobs TO k_results;
GRANT SELECT ON kestrel_jobs.receipts, certified.scope_versions, certified.authorized_members TO k_results;
COMMIT;
