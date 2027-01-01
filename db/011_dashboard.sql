-- K29. Only a verified, leased, successful turn can advance a private revision.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;

-- FOR UPDATE requires one column privilege. Neither runtime may move the pointer directly.
GRANT UPDATE(revision) ON dashboards TO k_api,k_worker;
CREATE FUNCTION kestrel.protect_dashboard_pointer() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF current_user IN ('k_worker','k_api') THEN
        RAISE EXCEPTION 'dashboard pointer requires a committed turn' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_pointer BEFORE UPDATE ON dashboards
    FOR EACH ROW EXECUTE FUNCTION protect_dashboard_pointer();

-- Issued writes can only remain uncertain or obtain a checked, immutable receipt.
CREATE FUNCTION kestrel.guard_private_intent() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,kestrel AS $$
DECLARE
    doc jsonb := NEW.metadata;
    step text := doc->>'step';
BEGIN
    IF current_user<>'k_worker' THEN RETURN NEW; END IF;
    IF NEW.kind NOT IN ('chart','dashboard','preview') THEN
        IF NEW.step_key LIKE 'bi.v1.%' THEN RAISE EXCEPTION 'reserved namespace' USING ERRCODE='23514'; END IF;
        RETURN NEW;
    END IF;
    IF NEW.step_key IS DISTINCT FROM 'bi.v1.' || step
        OR doc->>'adapter' IS DISTINCT FROM 'superset-6.1.0/v1'
        OR doc->>'marker' IS DISTINCT FROM NEW.operation_id::text
        OR doc#>>'{spec,schema_version}' IS DISTINCT FROM '1'
        OR NEW.kind IS DISTINCT FROM (CASE
            WHEN step IN ('preview_bar','preview_table') THEN 'preview'
            WHEN step IN ('chart_bar','chart_table') THEN 'chart'
            WHEN step IN ('draft','layout') THEN 'dashboard' END)
        OR octet_length(doc::text)>4096 OR NEW.input_digest!~'^[a-f0-9]{64}$'
        OR coalesce(doc->>'wire','')!~'^[a-f0-9]{64}$'
        OR (NEW.status='succeeded' AND (
             coalesce(doc#>>'{receipt,version}','')!~'^[a-f0-9]{64}$'
             OR coalesce(doc#>>'{receipt,native}','')!~'^[1-9][0-9]{0,9}$'
             OR NEW.external_ref IS DISTINCT FROM doc#>>'{receipt,native}'))
        OR (NEW.status<>'succeeded' AND (doc?'receipt' OR NEW.external_ref IS NOT NULL))
        OR (TG_OP='UPDATE' AND ((doc-'receipt') IS DISTINCT FROM OLD.metadata
            OR (OLD.status IN ('dispatching','unknown') AND NEW.kind<>'preview'
                AND NEW.status NOT IN ('unknown','succeeded')))) THEN
        RAISE EXCEPTION 'invalid private operation' USING ERRCODE='23514';
    END IF;
    IF NOT EXISTS(SELECT FROM current_grants() g JOIN turns t ON t.turn_id=NEW.turn_id
        WHERE t.tenant_id=NEW.tenant_id AND t.admitted_policy=g.policy_revision
        AND t.admitted_scope=g.scope_ref AND g.role_name='business_analyst' AND g.can_analyze
        AND g.read_result AND g.view_dashboard AND g.edit_dashboard) THEN
        RAISE EXCEPTION 'private operation not permitted' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_private_intent BEFORE INSERT OR UPDATE ON operations
    FOR EACH ROW EXECUTE FUNCTION guard_private_intent();
CREATE UNIQUE INDEX one_private_chart ON operations(
    tenant_id,(metadata#>>'{spec,binding,instance}'),external_ref)
    WHERE kind='chart' AND status='succeeded' AND step_key LIKE 'bi.v1.%';
CREATE UNIQUE INDEX one_private_draft ON operations(
    tenant_id,(metadata#>>'{spec,binding,instance}'),external_ref)
    WHERE step_key='bi.v1.draft' AND status='succeeded';

-- SELECT locks are acquired by the application in dashboard, turn, branch, effect order.
-- The function is trigger-only. It derives the changes entirely from this turn, never API fields.
CREATE FUNCTION kestrel.attach_private_revision() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,kestrel,pg_temp AS $$
DECLARE
    doc jsonb;
    logical uuid;
    desired integer;
    final_op uuid;
    native text;
    version_hash text;
    tiles jsonb;
    ref uuid;
    parent uuid;
BEGIN
    IF NOT EXISTS (SELECT FROM operations o WHERE (o.tenant_id,o.turn_id)=(OLD.tenant_id,OLD.turn_id)
                   AND o.step_key LIKE 'bi.v1.%') THEN
        IF OLD.base_revision IS NOT NULL THEN
            RAISE EXCEPTION 'edit has no protected intent' USING ERRCODE='23514';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status NOT IN ('running','reconciling') OR OLD.cancel_requested_at IS NOT NULL
        OR OLD.lease_token IS NULL OR OLD.lease_token IS DISTINCT FROM
           nullif(current_setting('kestrel.lease_token',true),'')::uuid
        OR OLD.lease_until<=clock_timestamp() OR OLD.deadline_at<=clock_timestamp()
        OR OLD.tenant_id IS DISTINCT FROM nullif(current_setting('kestrel.tenant_id',true),'')::uuid
        OR NOT EXISTS (SELECT FROM threads h, current_grants() g
             WHERE (h.tenant_id,h.thread_id)=(OLD.tenant_id,OLD.thread_id)
               AND h.owner_id=nullif(current_setting('kestrel.principal_id',true),'')::uuid
               AND h.archived_at IS NULL AND g.policy_revision=OLD.admitted_policy
               AND g.scope_ref=OLD.admitted_scope AND g.role_name='business_analyst'
               AND g.can_analyze AND g.read_result AND g.view_dashboard AND g.edit_dashboard) THEN
        RAISE EXCEPTION 'stale private revision' USING ERRCODE='K0002';
    END IF;
    SELECT o.metadata->'spec',o.operation_id,o.external_ref,o.metadata#>>'{receipt,version}'
      INTO STRICT doc, final_op, native, version_hash FROM operations o
     WHERE (o.tenant_id,o.turn_id)=(OLD.tenant_id,OLD.turn_id)
       AND o.step_key='bi.v1.layout' AND o.status='succeeded';
    logical := (doc->>'dashboard')::uuid;
    desired := (doc->>'revision')::integer;
    ref := (doc->>'result')::uuid;
    parent := (doc->>'cohort')::uuid;
    IF desired IS DISTINCT FROM coalesce(OLD.base_revision,0)+1
       OR (OLD.base_revision IS NULL AND (OLD.dashboard_id IS NOT NULL OR doc->>'previous' IS NOT NULL))
       OR (OLD.base_revision IS NOT NULL AND OLD.dashboard_id IS DISTINCT FROM logical)
       OR NOT EXISTS (SELECT FROM analysis_states s WHERE (s.tenant_id,s.turn_id)=(OLD.tenant_id,OLD.turn_id)
                      AND s.result_id=ref AND s.cohort_result_id=parent)
       OR (SELECT count(*) FROM results r WHERE (r.tenant_id,r.thread_id)=(OLD.tenant_id,OLD.thread_id)
             AND r.result_id IN (ref,parent) AND r.scope_ref=OLD.admitted_scope
             AND r.expires_at>clock_timestamp() AND r.revoked_at IS NULL)<>2
       OR (SELECT count(*) FROM operations o WHERE (o.tenant_id,o.turn_id)=(OLD.tenant_id,OLD.turn_id)
             AND o.step_key LIKE 'bi.v1.%' AND o.status='succeeded' AND o.metadata->'spec'=doc
             AND (o.step_key<>'bi.v1.draft' OR o.external_ref=native))<>6 THEN
        RAISE EXCEPTION 'incomplete private revision' USING ERRCODE='23514';
    END IF;
    SELECT jsonb_object_agg(substr(o.step_key,13),o.metadata->'receipt'||jsonb_build_object('marker',o.operation_id))
      INTO STRICT tiles FROM operations o WHERE (o.tenant_id,o.turn_id)=(OLD.tenant_id,OLD.turn_id)
       AND o.step_key IN ('bi.v1.chart_bar','bi.v1.chart_table');
    IF tiles#>>'{bar,native}' IS NOT DISTINCT FROM tiles#>>'{table,native}' THEN
        RAISE EXCEPTION 'distinct chart copies required' USING ERRCODE='23514';
    END IF;
    -- Superset numeric IDs are local to a metadata installation. Keep the stable
    -- registered database UUID in every native reference, across TLS rotations.
    native:=(doc#>>'{binding,instance}')::uuid::text || ':' || native;
    IF desired=1 THEN
        INSERT INTO dashboards(tenant_id,thread_id,dashboard_id,native_id,revision,native_version)
        VALUES(OLD.tenant_id,OLD.thread_id,logical,native,desired,version_hash);
    ELSE
        UPDATE dashboards SET revision=desired,native_id=native,native_version=version_hash
         WHERE (tenant_id,thread_id,dashboard_id)=(OLD.tenant_id,OLD.thread_id,logical)
           AND revision=OLD.base_revision AND native_version=doc->>'previous' AND native_id<>native;
        IF NOT FOUND THEN RAISE EXCEPTION 'revision changed' USING ERRCODE='K0029'; END IF;
    END IF;
    INSERT INTO dashboard_revisions(tenant_id,thread_id,dashboard_id,revision,operation_id,result_id,
                                    spec,chart_map,native_id,native_version)
      VALUES (OLD.tenant_id,OLD.thread_id,logical,desired,final_op,ref,doc,tiles,native,version_hash);
    NEW.dashboard_id:=logical;
    RETURN NEW;
END $$;
CREATE TRIGGER attach_private_revision BEFORE UPDATE OF status ON turns FOR EACH ROW
    WHEN (NEW.status='succeeded' AND OLD.status<>'succeeded') EXECUTE FUNCTION attach_private_revision();
REVOKE ALL ON FUNCTION protect_dashboard_pointer(),guard_private_intent(),attach_private_revision() FROM PUBLIC;
COMMIT;
