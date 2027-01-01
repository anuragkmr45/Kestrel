-- Additive correction for an installed feedback schema. Both direct RLS and
-- the trigger must reject a technically settled response with no reviewable plan.
ALTER POLICY own_report ON kestrel.live_feedback USING (
    EXISTS (SELECT FROM kestrel.live_requests r
      WHERE (r.tenant_id,r.owner_id,r.command_id)=
            (live_feedback.tenant_id,live_feedback.owner_id,live_feedback.command_id)
        AND r.policy_revision=nullif(current_setting('kestrel.policy_revision',true),'')::uuid
        AND r.expires_at>clock_timestamp() AND r.finished_at IS NOT NULL
        AND r.phase IN ('answered','unsupported','clarify') AND r.accounted)
);

CREATE FUNCTION kestrel.require_reviewable_result() RETURNS trigger LANGUAGE plpgsql
    SET search_path=pg_catalog AS $$
BEGIN
    IF NOT EXISTS(SELECT FROM kestrel.live_requests r
           WHERE (r.tenant_id,r.owner_id,r.command_id)=(NEW.tenant_id,NEW.owner_id,NEW.command_id)
             AND r.phase IN ('answered','unsupported','clarify')
             AND r.finished_at IS NOT NULL AND r.accounted AND NOT r.model_rejected)
    THEN RAISE insufficient_privilege USING MESSAGE='No reviewable analytical response'; END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.require_reviewable_result() FROM PUBLIC;
CREATE TRIGGER feedback_result BEFORE INSERT ON kestrel.live_feedback
    FOR EACH ROW EXECUTE FUNCTION kestrel.require_reviewable_result();
