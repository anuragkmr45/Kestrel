-- R04 + K08. Grant invalidation and lease fencing must commit together.
-- No runtime login can update the principal or entitlement rows.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;
CREATE FUNCTION kestrel.revoke_open_work() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,kestrel AS $$
DECLARE
    task record;
    pending boolean;
BEGIN
    -- Bind() takes shared locks on the principal and entitlement before the
    -- turn. Administrative changes follow that lock order. Never rebind work
    -- to the new permission version or expose the old result to a new actor.
    FOR task IN
        SELECT t.tenant_id,t.turn_id,t.correlation_id,t.admitted_policy,t.status
        FROM turns t JOIN threads h USING(tenant_id,thread_id)
        WHERE t.tenant_id=OLD.tenant_id AND h.owner_id=OLD.principal_id
          AND t.status IN ('queued','running','needs_input','reconciling')
          AND t.reason_code IS DISTINCT FROM 'scope_denied'
        ORDER BY t.turn_id FOR UPDATE OF t
    LOOP
        SELECT EXISTS (SELECT FROM operations o
            WHERE (o.tenant_id,o.turn_id)=(task.tenant_id,task.turn_id)
              AND o.status IN ('reserved','dispatching','unknown')) INTO pending;
        IF pending THEN
            -- An issued effect cannot safely be declared absent. Preserve the
            -- ledger and require a separately authorized reconciliation.
            UPDATE turns SET status='reconciling',stage='reconcile',reason_code='scope_denied',
                cancel_requested_at=coalesce(cancel_requested_at,clock_timestamp()),
                lease_token=NULL,lease_until=NULL
            WHERE tenant_id=task.tenant_id AND turn_id=task.turn_id;
        ELSE
            UPDATE turns SET status='denied',stage='stop',reason_code='scope_denied',
                lease_token=NULL,lease_until=NULL,finished_at=clock_timestamp()
            WHERE tenant_id=task.tenant_id AND turn_id=task.turn_id;
        END IF;
        PERFORM append_event(task.tenant_id,task.turn_id);
        INSERT INTO audit(tenant_id,audit_id,principal_id,turn_id,action,decision,policy_revision,trace_ref)
        VALUES(task.tenant_id,gen_random_uuid(),OLD.principal_id,task.turn_id,'revoke_work',
               CASE WHEN pending THEN 'review_required' ELSE 'denied' END,
               coalesce(task.admitted_policy,'unbound'),task.correlation_id::text);
    END LOOP;
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION kestrel.revoke_open_work() FROM PUBLIC;
CREATE TRIGGER revoked_grants AFTER UPDATE OR DELETE ON entitlements
    FOR EACH ROW EXECUTE FUNCTION kestrel.revoke_open_work();
-- Also invalidate pre-R04 admissions without an entitlement row.
CREATE TRIGGER revoked_identity AFTER UPDATE OF subject,issuer,disabled_at ON principals
    FOR EACH ROW EXECUTE FUNCTION kestrel.revoke_open_work();
COMMIT;
