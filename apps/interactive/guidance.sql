-- Display-only, scoped analytical notes. No model, evaluator, executor or API write grants.
SET LOCAL ROLE k_warehouse_owner;
SET LOCAL search_path=pg_catalog;

-- Reserve the whole paraphrase family before authoring. No benchmark text is stored here.
CREATE TABLE insight.guide_family (
    family text PRIMARY KEY CHECK (family ~ '^[a-z][a-z0-9_-]{2,63}$'),
    purpose text NOT NULL CHECK (purpose IN ('reference','evaluation')),
    UNIQUE(family,purpose)
);
CREATE TABLE insight.guide (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family text NOT NULL,
    purpose text NOT NULL DEFAULT 'reference' CHECK (purpose='reference'),
    version integer NOT NULL CHECK (version>0),
    tenant uuid NOT NULL, principal uuid NOT NULL, scope text NOT NULL, scope_version uuid NOT NULL,
    relation oid NOT NULL,
    kind text NOT NULL CHECK(kind IN ('example','pattern','calculation','rule','lineage')),
    title text NOT NULL CHECK (length(title) BETWEEN 1 AND 100),
    provenance text NOT NULL CHECK (length(provenance) BETWEEN 1 AND 120),
    business_owner text NOT NULL CHECK (length(business_owner) BETWEEN 1 AND 80),
    author text NOT NULL CHECK (author ~ '^[a-z][a-z0-9_-]{2,63}$'),
    applies text NOT NULL CHECK (length(applies) BETWEEN 1 AND 180),
    body text NOT NULL CHECK (length(body) BETWEEN 1 AND 500),
    exceptions text NOT NULL CHECK (length(exceptions)<=240),
    fiscal_calendar text NOT NULL CHECK (length(fiscal_calendar)<=80),
    fresh_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL,
    CHECK (isfinite(expires_at) AND expires_at>created_at),
    CHECK (fresh_at IS NULL OR (isfinite(fresh_at) AND fresh_at<=created_at)),
    terms tsvector GENERATED ALWAYS AS
        (to_tsvector('english'::regconfig,title||' '||applies||' '||body)) STORED,
    FOREIGN KEY(family,purpose) REFERENCES insight.guide_family(family,purpose),
    UNIQUE (family,version)
);
CREATE INDEX guide_anchor ON insight.guide (relation,id);
CREATE INDEX guide_search ON insight.guide USING gin(terms);

-- A revision can bind several sources. A missing column, changed definition, renamed
-- object or revoke/regrant invalidates its old stamp, even after permissions return.
CREATE TABLE insight.guide_binding (
    guide uuid REFERENCES insight.guide(id),
    relation oid NOT NULL, category text NOT NULL CHECK(category IN ('table','metric','column')),
    item text NOT NULL, stamp timestamptz NOT NULL,
    PRIMARY KEY(guide,relation,category,item)
);
CREATE TABLE insight.guide_link (
    guide uuid REFERENCES insight.guide(id),
    lhs oid NOT NULL, lhs_att smallint NOT NULL, rhs oid NOT NULL, rhs_att smallint NOT NULL,
    kind text NOT NULL, origin text NOT NULL,
    PRIMARY KEY(guide,lhs,lhs_att,rhs,rhs_att)
);
CREATE TABLE insight.guide_decision (
    guide uuid REFERENCES insight.guide(id),
    state text NOT NULL CHECK(state IN ('approved','withdrawn')),
    reviewer text NOT NULL CHECK(reviewer ~ '^[a-z][a-z0-9_-]{2,63}$'),
    decided_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(guide,state)
);

CREATE FUNCTION insight.guard_guide() RETURNS trigger LANGUAGE plpgsql
    SET search_path=pg_catalog AS $$
BEGIN
    IF TG_OP<>'INSERT' THEN
        RAISE EXCEPTION 'Append a new version or withdrawal';
    END IF;
    PERFORM 1 FROM insight.guide WHERE id=NEW.guide FOR UPDATE;
    IF TG_TABLE_NAME IN ('guide_binding','guide_link') THEN
        IF EXISTS(SELECT FROM insight.guide_decision WHERE guide=NEW.guide) THEN
            RAISE EXCEPTION 'Reviewed references are sealed';
        END IF;
    ELSE
        IF EXISTS(SELECT FROM insight.guide WHERE id=NEW.guide AND author=NEW.reviewer)
          OR EXISTS(SELECT FROM insight.guide_decision WHERE guide=NEW.guide AND state='withdrawn')
          OR (NEW.state='approved' AND NOT EXISTS(
              SELECT FROM insight.guide g JOIN insight.guide_binding b
                ON g.id=b.guide AND b.relation=g.relation AND b.category='table'
              WHERE g.id=NEW.guide))
        THEN RAISE EXCEPTION 'Independent review and source binding required'; END IF;
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION insight.guard_guide() FROM PUBLIC;
CREATE TRIGGER preserve_family BEFORE UPDATE OR DELETE OR TRUNCATE ON insight.guide_family
    FOR EACH STATEMENT EXECUTE FUNCTION insight.guard_guide();
CREATE TRIGGER preserve_guide BEFORE UPDATE OR DELETE OR TRUNCATE ON insight.guide
    FOR EACH STATEMENT EXECUTE FUNCTION insight.guard_guide();
CREATE TRIGGER preserve_binding BEFORE UPDATE OR DELETE OR TRUNCATE ON insight.guide_binding
    FOR EACH STATEMENT EXECUTE FUNCTION insight.guard_guide();
CREATE TRIGGER preserve_link BEFORE UPDATE OR DELETE OR TRUNCATE ON insight.guide_link
    FOR EACH STATEMENT EXECUTE FUNCTION insight.guard_guide();
CREATE TRIGGER preserve_decision BEFORE UPDATE OR DELETE OR TRUNCATE ON insight.guide_decision
    FOR EACH STATEMENT EXECUTE FUNCTION insight.guard_guide();
CREATE TRIGGER seal_binding BEFORE INSERT ON insight.guide_binding
    FOR EACH ROW EXECUTE FUNCTION insight.guard_guide();
CREATE TRIGGER seal_link BEFORE INSERT ON insight.guide_link
    FOR EACH ROW EXECUTE FUNCTION insight.guard_guide();
CREATE TRIGGER seal_decision BEFORE INSERT ON insight.guide_decision
    FOR EACH ROW EXECUTE FUNCTION insight.guard_guide();

-- Only the current approved revision is visible. Retiring or expiring it must
-- never make a previously superseded version visible again.
CREATE VIEW insight.current_reference WITH (security_barrier=true) AS
SELECT g.*
FROM insight.guide g
JOIN insight.subject s ON (g.tenant,g.principal,g.scope,g.scope_version)=(s.tenant,s.principal,s.scope,s.version)
JOIN insight.guide_decision r ON r.guide=g.id AND r.state='approved'
WHERE g.expires_at>clock_timestamp() AND s.expires_at>=g.expires_at
 AND NOT EXISTS(SELECT FROM insight.guide_decision WHERE guide=g.id AND state='withdrawn')
 AND NOT EXISTS(SELECT FROM insight.guide v JOIN insight.guide_decision newer
                ON newer.guide=v.id AND newer.state='approved'
                WHERE v.family=g.family AND v.version>g.version)
 AND NOT EXISTS(SELECT FROM insight.guide_binding b
                LEFT JOIN insight.document d USING(relation,category,item)
                WHERE b.guide=g.id AND b.stamp IS DISTINCT FROM d.changed_at)
 AND NOT EXISTS(SELECT FROM insight.guide_link l
                LEFT JOIN insight.edge e USING(lhs,lhs_att,rhs,rhs_att,kind,origin)
                WHERE l.guide=g.id AND e.lhs IS NULL);

-- The internal projection above is owner-only. The application view must also enforce
-- the caller's subject, catalogue dirty flag, scope expiry and account version.
CREATE VIEW insight.reviewed_guide WITH (security_barrier=true) AS
SELECT g.id,g.relation,g.kind,g.title,g.version,g.provenance,g.business_owner,g.applies,g.body,
       g.exceptions,g.fiscal_calendar,g.fresh_at,g.expires_at,g.terms,
       ARRAY(SELECT (d.detail->>'schema')||'.'||d.label
             FROM insight.guide_binding b JOIN insight.document d USING(relation,category,item)
             WHERE b.guide=g.id AND b.category='table' ORDER BY 1 LIMIT 6) AS sources,
       ARRAY(SELECT d.label||' v'||(d.detail->>'version')
             FROM insight.guide_binding b JOIN insight.document d USING(relation,category,item)
             WHERE b.guide=g.id AND b.category='metric' ORDER BY 1 LIMIT 8) AS metrics
FROM insight.current_reference g
JOIN insight.current_scope a ON a.version=g.scope_version;
GRANT SELECT ON insight.reviewed_guide TO k_results;
