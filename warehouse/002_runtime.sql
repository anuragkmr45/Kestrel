-- Only the reviewed adapter can record a receipt. Business data remains read-only.
BEGIN;
GRANT USAGE ON SCHEMA kestrel_jobs TO k_executor;
GRANT SELECT ON kestrel_jobs.receipts TO k_executor;
GRANT INSERT (tenant_id, operation_id, principal_id, scope_ref, request, status, expires_at)
    ON kestrel_jobs.receipts TO k_executor;
GRANT UPDATE (status, result_id, payload) ON kestrel_jobs.receipts TO k_executor;
COMMIT;
