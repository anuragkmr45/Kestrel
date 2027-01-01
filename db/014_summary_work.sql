-- R09. One coalesced, disposable hint per branch. Never store prompts or answers.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;
CREATE TABLE kestrel.summary_work (
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    branch_version bigint NOT NULL CHECK (branch_version BETWEEN 4 AND 9007199254740991),
    input_units integer NOT NULL CHECK (input_units BETWEEN 0 AND 6144),
    due_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    PRIMARY KEY (tenant_id,branch_id),
    FOREIGN KEY (tenant_id,branch_id) REFERENCES branches ON DELETE CASCADE,
    FOREIGN KEY (tenant_id,owner_id) REFERENCES principals
);
CREATE INDEX summary_due ON summary_work (tenant_id,owner_id,due_at,branch_id);
ALTER TABLE summary_work ENABLE ROW LEVEL SECURITY;
CREATE POLICY owner_work ON summary_work TO k_worker USING (
    tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
    AND owner_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
    AND EXISTS (
        SELECT FROM branches b JOIN threads h USING (tenant_id,thread_id)
        WHERE (b.tenant_id,b.branch_id,h.owner_id)=
              (summary_work.tenant_id,summary_work.branch_id,summary_work.owner_id)
    )
);
GRANT SELECT,INSERT,DELETE ON summary_work TO k_worker;
GRANT UPDATE (branch_version,input_units,due_at) ON summary_work TO k_worker;
COMMIT;
