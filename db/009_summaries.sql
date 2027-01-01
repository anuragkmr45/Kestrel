-- R09. Old uncited versions have no authority. Leave them in place and unreadable.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;
ALTER TABLE summaries
    ADD COLUMN schema_version smallint,
    ADD COLUMN branch_version bigint,
    ADD COLUMN scope_ref text,
    ADD COLUMN policy_revision text,
    ADD COLUMN catalogue_id uuid,
    ADD COLUMN expires_at timestamptz,
    ADD FOREIGN KEY (tenant_id,catalogue_id) REFERENCES catalogue_releases,
    ADD CONSTRAINT cited_summary CHECK (
        schema_version IS NOT NULL AND schema_version=1
        AND branch_version IS NOT NULL AND branch_version BETWEEN 4 AND 9007199254740991
        AND scope_ref IS NOT NULL AND policy_revision IS NOT NULL AND catalogue_id IS NOT NULL
        AND expires_at IS NOT NULL AND expires_at>created_at
        AND expires_at<=created_at+interval '7 days'
        AND cardinality(source_turn_ids)=least(8,branch_version-3)
        AND through_turn_id=source_turn_ids[1] AND array_position(source_turn_ids,NULL) IS NULL
        AND octet_length(body) BETWEEN 1 AND 2048
        AND omissions=ARRAY['raw_text','values','older_context']::text[]
    ) NOT VALID;

CREATE UNIQUE INDEX committed_branch_turns ON turns(tenant_id,branch_id,expected_version)
    WHERE status='succeeded';
CREATE UNIQUE INDEX cited_branch_revision ON summaries
    (tenant_id,branch_id,policy_revision,catalogue_id,branch_version DESC);
CREATE INDEX summary_expiry ON summaries(expires_at) WHERE expires_at IS NOT NULL;

-- Restrict old worker grants to currently usable records. The application also
-- rechecks each cited receipt against the independently authorized warehouse.
CREATE POLICY current_summary ON summaries AS RESTRICTIVE FOR ALL TO k_worker USING (
    schema_version=1 AND expires_at>statement_timestamp()
    AND policy_revision=current_setting('kestrel.policy_revision',true)
    AND scope_ref=current_setting('kestrel.scope_ref',true)
    AND EXISTS (
        SELECT FROM catalogue_releases r
        WHERE (r.tenant_id,r.catalogue_id)=(summaries.tenant_id,summaries.catalogue_id)
          AND r.domain='sales' AND r.status='active'
    ) AND EXISTS (
        SELECT FROM branches b JOIN threads h USING(tenant_id,thread_id)
        WHERE (b.tenant_id,b.branch_id)=(summaries.tenant_id,summaries.branch_id)
          AND b.version>=summaries.branch_version AND h.archived_at IS NULL
    ) AND NOT EXISTS (
        SELECT FROM unnest(summaries.source_turn_ids) AS cited(turn_id)
        WHERE NOT EXISTS (
            SELECT FROM turns t JOIN analysis_states s USING(tenant_id,thread_id,turn_id)
            WHERE t.tenant_id=summaries.tenant_id AND t.branch_id=summaries.branch_id
              AND t.turn_id=cited.turn_id AND t.status='succeeded'
              AND t.admitted_scope=summaries.scope_ref AND t.admitted_policy=summaries.policy_revision
              AND s.result_id IS NOT NULL AND NOT EXISTS (
                  SELECT FROM unnest(ARRAY[s.result_id,s.cohort_result_id,t.referenced_result_id,
                      (t.checkpoint->>'verified_result_id')::uuid]) refs(rid)
                  WHERE rid IS NOT NULL AND NOT EXISTS (
                      SELECT FROM results r WHERE r.tenant_id=t.tenant_id AND r.thread_id=t.thread_id
                        AND r.result_id=rid AND r.scope_ref=summaries.scope_ref
                        AND r.revoked_at IS NULL AND r.expires_at>statement_timestamp()
                  )
              )
        )
    )
);

-- A single boolean is sufficient for deferring background work under load.
CREATE FUNCTION kestrel.interactive_idle() RETURNS boolean LANGUAGE sql STABLE
SECURITY DEFINER SET search_path=pg_catalog AS $$
    SELECT NOT EXISTS (SELECT FROM kestrel.turns
        WHERE status IN ('queued','running') OR (status='reconciling' AND lease_until>statement_timestamp()))
$$;
REVOKE ALL ON FUNCTION kestrel.interactive_idle() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kestrel.interactive_idle() TO k_worker;

-- Serialise publication against admission and branch advance, without retaining
-- a control lock across any external request. Only typed source topics can be saved.
CREATE FUNCTION kestrel.validate_summary() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,kestrel AS $$
DECLARE
    citations uuid[];
    expected jsonb;
BEGIN
    PERFORM 1 FROM branches b
    WHERE (b.tenant_id,b.branch_id,b.version)=(NEW.tenant_id,NEW.branch_id,NEW.branch_version)
    FOR SHARE;
    IF NOT FOUND OR NOT interactive_idle() OR NEW.expires_at<=clock_timestamp() THEN
        RAISE EXCEPTION 'stale summary' USING ERRCODE='K0005';
    END IF;
    SELECT array_agg(t.turn_id ORDER BY t.expected_version DESC),
           jsonb_agg(jsonb_build_object(
               'source',t.expected_version+1,
               'topic', CASE
                    WHEN s.state#>>'{analysis,population}'='rank' THEN 'ranked'
                    WHEN s.state#>>'{analysis,population}'='fixed' THEN 'retained'
                    WHEN s.state#>'{analysis,comparison_period}' IS NOT NULL THEN 'monthly'
                    ELSE 'annual' END
           ) ORDER BY t.expected_version DESC)
      INTO citations,expected
      FROM turns t JOIN analysis_states s USING(tenant_id,turn_id,thread_id)
      JOIN results r USING(tenant_id,thread_id,result_id)
      WHERE t.tenant_id=NEW.tenant_id AND t.branch_id=NEW.branch_id AND t.status='succeeded'
        AND t.expected_version>=greatest(0,NEW.branch_version-11)
        AND t.expected_version<NEW.branch_version-3
        AND t.admitted_policy=NEW.policy_revision AND t.admitted_scope=NEW.scope_ref
        AND r.scope_ref=NEW.scope_ref AND r.expires_at>clock_timestamp() AND r.revoked_at IS NULL;
    IF citations IS DISTINCT FROM NEW.source_turn_ids OR expected IS DISTINCT FROM NEW.body::jsonb THEN
        RAISE EXCEPTION 'invalid summary sources' USING ERRCODE='K0005';
    END IF;
    -- Canonicalize even a valid JSON document containing redundant object keys.
    NEW.body := expected::text;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.validate_summary() FROM PUBLIC;
CREATE TRIGGER validate_summary BEFORE INSERT ON summaries
    FOR EACH ROW EXECUTE FUNCTION kestrel.validate_summary();
COMMIT;
