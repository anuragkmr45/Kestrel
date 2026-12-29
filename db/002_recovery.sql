-- Control database upgrade from 0.2. Stop writers and inspect legacy rows first.
BEGIN;
SET LOCAL search_path = pg_catalog, kestrel;

-- One logical analysis per turn. Historical operations stay intact. A duplicate
-- legacy primary needs operator classification before this migration can commit.
ALTER TABLE kestrel.operations DROP CONSTRAINT operations_kind_check;
ALTER TABLE kestrel.operations ADD CONSTRAINT operations_kind_check
    CHECK (kind IN ('query','preview','cohort','chart','dashboard'));
CREATE UNIQUE INDEX one_primary_analysis ON kestrel.operations (tenant_id,turn_id)
    WHERE kind = 'query';

CREATE FUNCTION kestrel.guard_resume() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, kestrel AS $$
BEGIN
    IF OLD.lease_token IS NULL OR OLD.lease_until <= clock_timestamp()
       OR OLD.lease_token IS DISTINCT FROM nullif(current_setting('kestrel.lease_token',true),'')::uuid
       OR NEW.lease_token IS DISTINCT FROM OLD.lease_token THEN
        RAISE EXCEPTION 'resume needs the current recovery lease' USING ERRCODE='K0002';
    END IF;
    IF NEW.deadline_at IS DISTINCT FROM OLD.deadline_at OR NEW.cancel_requested_at IS NOT NULL OR OLD.cancel_requested_at IS NOT NULL
       OR OLD.deadline_at IS NULL OR OLD.deadline_at <= clock_timestamp() THEN
        RAISE EXCEPTION 'resume needs active budget and no cancellation' USING ERRCODE='K0004';
    END IF;
    IF EXISTS (SELECT FROM operations WHERE tenant_id=OLD.tenant_id AND turn_id=OLD.turn_id
               AND status IN ('dispatching','unknown')) THEN
        RAISE EXCEPTION 'settle issued operations before resuming' USING ERRCODE='K0003';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_resume BEFORE UPDATE OF status ON kestrel.turns
    FOR EACH ROW WHEN (OLD.status='reconciling' AND NEW.status='running')
    EXECUTE FUNCTION kestrel.guard_resume();

-- Also fence a worker that has not yet changed the public turn status.
-- guard_operation has already locked the parent row and checked the lease.
CREATE FUNCTION kestrel.guard_pending() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, kestrel AS $$
BEGIN
    IF EXISTS (SELECT FROM operations WHERE tenant_id=NEW.tenant_id AND turn_id=NEW.turn_id
               AND operation_id<>NEW.operation_id AND status IN ('dispatching','unknown')) THEN
        RAISE EXCEPTION 'settle the outstanding operation first' USING ERRCODE='K0003';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_pending BEFORE INSERT OR UPDATE ON kestrel.operations
    FOR EACH ROW WHEN (NEW.status IN ('reserved','dispatching'))
    EXECUTE FUNCTION kestrel.guard_pending();
CREATE UNIQUE INDEX one_outstanding_dispatch ON kestrel.operations (tenant_id,turn_id)
    WHERE status IN ('dispatching','unknown');

-- Validate the final jsonb value, including fields written by guard_turn.
-- Unstarted or pre-plan turns may have only the clock fields.
CREATE FUNCTION kestrel.valid_checkpoint(doc jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE STRICT SET search_path = pg_catalog AS $$
DECLARE
    field text;
    item jsonb;
BEGIN
    IF jsonb_typeof(doc)<>'object' OR doc ?& ARRAY['remaining_ms','deadline_utc'] THEN
        RETURN false;
    END IF;
    IF doc - ARRAY['remaining_ms','deadline_utc'] <> '{}'::jsonb
       AND doc->'schema_version' IS DISTINCT FROM '1'::jsonb THEN
        RETURN false;
    END IF;
    FOR field,item IN SELECT * FROM jsonb_each(doc) LOOP
        CASE
        WHEN field='schema_version' THEN
            IF item <> '1'::jsonb THEN RETURN false; END IF;
        WHEN field='next_node' THEN
            IF doc->>field NOT IN ('accepted','resolve','retrieve','clarify','resumed','plan',
               'validate','preflight','execute','verify','compose','render','reconcile',
               'complete','cancel','stop') OR jsonb_typeof(item)<>'string' THEN RETURN false; END IF;
        WHEN field='deadline_utc' THEN
            IF item <> 'null'::jsonb AND (jsonb_typeof(item)<>'string' OR
                length(doc->>field)>64 OR doc->>field !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T') THEN
                RETURN false;
            END IF;
        WHEN field IN ('source_branch_version','evidence_revision','visits','remaining_ms') THEN
            IF item::text !~ '^[0-9]{1,16}$' THEN RETURN false; END IF;
            IF field='visits' AND item::text::bigint > 32 THEN RETURN false; END IF;
            IF field='remaining_ms' AND item::text::bigint < 1 THEN RETURN false; END IF;
        WHEN field='attempts' THEN
            IF jsonb_typeof(item)<>'object' THEN RETURN false; END IF;
            IF item - ARRAY['transport','plan_repair','retrieval_repair','clarifications'] <> '{}'::jsonb
               OR EXISTS (SELECT FROM jsonb_each(item) a
                          WHERE a.value::text !~ '^[0-9]$' OR a.value >
                           CASE a.key WHEN 'transport' THEN '6'::jsonb
                                      WHEN 'clarifications' THEN '2'::jsonb ELSE '1'::jsonb END)
            THEN RETURN false; END IF;
        WHEN field IN ('scope_ref','plan_ref','summary_id','verified_result_id','operation_id',
                       'proposal_ref','release_id','catalogue_id') THEN
            IF jsonb_typeof(item)<>'string' OR length(doc->>field) NOT BETWEEN 1 AND 256 THEN
                RETURN false;
            END IF;
        ELSE RETURN false;
        END CASE;
    END LOOP;
    RETURN true;
END $$;
ALTER TABLE kestrel.turns ADD CONSTRAINT checkpoint_bytes
    CHECK (octet_length(convert_to(checkpoint::text,'UTF8')) < 65536);
ALTER TABLE kestrel.turns ADD CONSTRAINT checkpoint_v1 CHECK (kestrel.valid_checkpoint(checkpoint));

-- Tenant RLS from 001 remains in force. Private records additionally require a
-- transaction-local active principal. Policy subqueries follow a one-way chain.
CREATE POLICY active_identity ON kestrel.principals AS RESTRICTIVE
    USING (principal_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
           AND disabled_at IS NULL);
CREATE POLICY active_owner ON kestrel.threads AS RESTRICTIVE
    USING (EXISTS (SELECT FROM kestrel.principals p
                   WHERE p.tenant_id=threads.tenant_id AND p.principal_id=threads.owner_id));
DO $$
DECLARE
    rel text;
BEGIN
    FOREACH rel IN ARRAY ARRAY['idempotency','audit'] LOOP
        EXECUTE format('CREATE POLICY by_actor ON kestrel.%I AS RESTRICTIVE
            USING (EXISTS (SELECT FROM kestrel.principals p
                           WHERE p.tenant_id=%I.tenant_id AND p.principal_id=%I.principal_id))',
            rel,rel,rel);
    END LOOP;
    FOREACH rel IN ARRAY ARRAY['branches','turns','operations','results','analysis_states',
                               'dashboards','dashboard_revisions'] LOOP
        EXECUTE format('CREATE POLICY by_thread ON kestrel.%I AS RESTRICTIVE
            USING (EXISTS (SELECT FROM kestrel.threads t
                           WHERE t.tenant_id=%I.tenant_id AND t.thread_id=%I.thread_id))',
            rel,rel,rel);
    END LOOP;
    FOREACH rel IN ARRAY ARRAY['turn_events','clarifications','feedback'] LOOP
        EXECUTE format('CREATE POLICY by_turn ON kestrel.%I AS RESTRICTIVE
            USING (EXISTS (SELECT FROM kestrel.turns t
                           WHERE t.tenant_id=%I.tenant_id AND t.turn_id=%I.turn_id))',
            rel,rel,rel);
    END LOOP;
END $$;
CREATE POLICY by_branch ON kestrel.summaries AS RESTRICTIVE
    USING (EXISTS (SELECT FROM kestrel.branches b
                   WHERE b.tenant_id=summaries.tenant_id AND b.branch_id=summaries.branch_id));
REVOKE ALL ON FUNCTION kestrel.valid_checkpoint(jsonb), kestrel.guard_resume(), kestrel.guard_pending() FROM PUBLIC;
COMMIT;
