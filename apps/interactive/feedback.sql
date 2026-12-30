-- Dynamic requests have their own command identities. The baseline turn feedback stays intact.
SET LOCAL ROLE k_control_owner;
SET LOCAL search_path=pg_catalog;

CREATE TABLE kestrel.live_feedback (
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    command_id uuid NOT NULL,
    feedback_id uuid NOT NULL,
    categories text[] NOT NULL,
    comment text NOT NULL CHECK(length(comment)<=300 AND comment !~ '[[:cntrl:]]'),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK(array_ndims(categories)=1 AND array_lower(categories,1)=1
          AND cardinality(categories) BETWEEN 1 AND 8 AND array_position(categories,NULL) IS NULL
          AND categories <@ ARRAY['wrong_answer','wrong_metric','missing_filter','wrong_grouping',
              'wrong_date','wrong_chart','wrong_definition','interpretation']::text[]),
    PRIMARY KEY (tenant_id,owner_id,feedback_id),
    UNIQUE (tenant_id,owner_id,command_id),
    FOREIGN KEY (tenant_id,owner_id,command_id) REFERENCES kestrel.live_requests
);
CREATE TABLE kestrel.live_correction (
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    feedback_id uuid NOT NULL,
    revision integer NOT NULL CHECK(revision BETWEEN 1 AND 64),
    review_ref text NOT NULL CHECK(review_ref ~ '^[A-Z][A-Z0-9-]{2,35}$'),
    explanation text CHECK(length(explanation) BETWEEN 1 AND 300 AND explanation !~ '[[:cntrl:]]'),
    reviewed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id,owner_id,feedback_id,revision),
    UNIQUE (tenant_id,owner_id,feedback_id,review_ref),
    FOREIGN KEY (tenant_id,owner_id,feedback_id) REFERENCES kestrel.live_feedback
);
ALTER TABLE kestrel.live_feedback ENABLE ROW LEVEL SECURITY;
ALTER TABLE kestrel.live_correction ENABLE ROW LEVEL SECURITY;

-- Existing request RLS verifies the subject, scope and unarchived thread. Restrict
-- historical reports to the same live policy. Unknown requests stay read-only.
CREATE POLICY own_report ON kestrel.live_feedback USING (
    EXISTS (SELECT FROM kestrel.live_requests r
      WHERE (r.tenant_id,r.owner_id,r.command_id)=
            (live_feedback.tenant_id,live_feedback.owner_id,live_feedback.command_id)
        AND r.policy_revision=nullif(current_setting('kestrel.policy_revision',true),'')::uuid
        AND r.expires_at>clock_timestamp()
        AND (r.phase IN ('answered','unsupported','clarify') OR r.model_rejected)
        AND r.accounted)
);
CREATE POLICY own_review ON kestrel.live_correction FOR SELECT USING (
    EXISTS (SELECT FROM kestrel.live_feedback f WHERE (f.tenant_id,f.owner_id,f.feedback_id)=
              (live_correction.tenant_id,live_correction.owner_id,live_correction.feedback_id))
);

CREATE FUNCTION kestrel.protect_feedback() RETURNS trigger LANGUAGE plpgsql
    SET search_path=pg_catalog AS $$
BEGIN
    IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Append-only feedback'; END IF;
    IF TG_TABLE_NAME='live_feedback' THEN
        IF current_user<>'k_api' OR NEW.categories IS DISTINCT FROM
            ARRAY(SELECT DISTINCT k COLLATE "C" FROM unnest(NEW.categories) k ORDER BY 1) OR
            NOT EXISTS(SELECT FROM kestrel.live_requests r
              WHERE (r.tenant_id,r.owner_id,r.command_id)=(NEW.tenant_id,NEW.owner_id,NEW.command_id)
                AND NOT EXISTS(SELECT FROM kestrel.live_requests u
                     WHERE (u.tenant_id,u.owner_id,u.thread_id)=(r.tenant_id,r.owner_id,r.thread_id)
                       AND u.phase='unknown'))
        THEN RAISE EXCEPTION 'Ineligible report'; END IF;
    ELSE
        IF current_user<>'k_control_owner' THEN RAISE EXCEPTION 'Operator review required'; END IF;
        PERFORM 1 FROM kestrel.live_feedback WHERE
            (tenant_id,owner_id,feedback_id)=(NEW.tenant_id,NEW.owner_id,NEW.feedback_id) FOR UPDATE;
        IF NEW.revision<>1+coalesce((SELECT max(revision) FROM kestrel.live_correction
            WHERE (tenant_id,owner_id,feedback_id)=(NEW.tenant_id,NEW.owner_id,NEW.feedback_id)),0)
            OR (NEW.explanation IS NULL AND NOT EXISTS(SELECT FROM kestrel.live_correction
                WHERE (tenant_id,owner_id,feedback_id,revision)=(NEW.tenant_id,NEW.owner_id,NEW.feedback_id,NEW.revision-1)
                  AND explanation IS NOT NULL))
        THEN RAISE EXCEPTION 'Invalid review order'; END IF;
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION kestrel.protect_feedback() FROM PUBLIC;
CREATE TRIGGER feedback_immutable BEFORE INSERT OR UPDATE OR DELETE ON kestrel.live_feedback
    FOR EACH ROW EXECUTE FUNCTION kestrel.protect_feedback();
CREATE TRIGGER review_immutable BEFORE INSERT OR UPDATE OR DELETE ON kestrel.live_correction
    FOR EACH ROW EXECUTE FUNCTION kestrel.protect_feedback();
GRANT SELECT,INSERT(tenant_id,owner_id,command_id,feedback_id,categories,comment)
    ON kestrel.live_feedback TO k_api;
GRANT SELECT(tenant_id,owner_id,feedback_id,revision,explanation)
    ON kestrel.live_correction TO k_api;
