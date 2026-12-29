-- Fresh synthetic deployment only. Do not run as a user-facing login.
BEGIN;
SET LOCAL search_path = pg_catalog, kestrel;
GRANT USAGE ON SCHEMA kestrel TO k_api, k_worker, k_catalogue;
GRANT SELECT ON principals, threads, branches, turns, idempotency, turn_events, clarifications,
    operations, results, analysis_states, dashboards, dashboard_revisions
    TO k_api, k_worker;
GRANT INSERT ON turn_events, audit TO k_api, k_worker;
GRANT INSERT ON threads, branches, idempotency, feedback TO k_api;
GRANT INSERT (tenant_id, turn_id, thread_id, branch_id, expected_version, input_text,
    referenced_result_id, dashboard_id, base_revision, release_id, catalogue_id) ON turns TO k_api;
GRANT UPDATE (cancel_requested_at, status, stage, event_seq, finished_at, reason_code)
    ON turns TO k_api;
GRANT UPDATE (answered_at, reply) ON clarifications TO k_api;
GRANT UPDATE (retain_until) ON idempotency TO k_api, k_worker;
-- SELECT FOR UPDATE requires UPDATE privilege on one column. Deny actual branch changes.
GRANT UPDATE (version) ON branches TO k_api;
CREATE FUNCTION kestrel.block_api_branch_update() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF current_user='k_api' THEN
        RAISE EXCEPTION 'branch changes require worker' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.block_api_branch_update() FROM PUBLIC;
CREATE TRIGGER block_api_branch_update BEFORE UPDATE ON branches
    FOR EACH ROW EXECUTE FUNCTION kestrel.block_api_branch_update();
GRANT EXECUTE ON FUNCTION kestrel.valid_checkpoint(jsonb),
    kestrel.append_event(uuid,uuid,jsonb) TO k_api, k_worker;
GRANT SELECT ON summaries TO k_worker;
GRANT INSERT ON operations, results, analysis_states, summaries, clarifications TO k_worker;
GRANT UPDATE (status, external_ref, metadata, updated_at) ON operations TO k_worker;
GRANT UPDATE (status, stage, checkpoint, lease_token, lease_until, deadline_at,
    attempt, event_seq, answer, reason_code, finished_at, catalogue_id) ON turns TO k_worker;
GRANT UPDATE (version, head_state_id) ON branches TO k_worker;
GRANT UPDATE (updated_at) ON threads TO k_worker;
GRANT EXECUTE ON FUNCTION kestrel.commit_success(uuid,uuid,uuid,uuid,jsonb,text,uuid,uuid,integer)
    TO k_worker;
GRANT SELECT ON catalogue_releases, catalogue_items, catalogue_links TO k_worker, k_catalogue;
GRANT INSERT ON catalogue_releases, catalogue_items, catalogue_links TO k_catalogue;
GRANT UPDATE (status) ON catalogue_releases TO k_catalogue;
GRANT UPDATE (revoked_at) ON catalogue_items TO k_catalogue;
COMMIT;
