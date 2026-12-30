-- Old linked references without both input stamps remain historical. Never
-- certify a previously unseen input when installing this revision.
CREATE TABLE insight.guide_invalidated (
    guide uuid PRIMARY KEY REFERENCES insight.guide(id)
);
CREATE INDEX guide_edge_ref ON insight.guide_link(lhs,lhs_att,rhs,rhs_att);
CREATE FUNCTION insight.bind_guide_edge() RETURNS trigger LANGUAGE plpgsql
    SET search_path=pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT FROM insight.edge WHERE
        (lhs,lhs_att,rhs,rhs_att,kind,origin)=(NEW.lhs,NEW.lhs_att,NEW.rhs,NEW.rhs_att,NEW.kind,NEW.origin))
    THEN RAISE EXCEPTION 'Unpublished relationship'; END IF;
    INSERT INTO insight.guide_binding(guide,relation,category,item,stamp)
        SELECT NEW.guide,d.relation,d.category,d.item,d.changed_at
        FROM insight.document d
        JOIN insight.guide_binding t ON t.guide=NEW.guide AND t.relation=d.relation AND t.category='table'
        WHERE d.category='column' AND (d.relation,d.item) IN
          ((NEW.lhs,NEW.lhs_att::text),(NEW.rhs,NEW.rhs_att::text))
        ON CONFLICT DO NOTHING;
    IF (SELECT count(*) FROM insight.guide_binding WHERE guide=NEW.guide AND category='column'
          AND (relation,item) IN ((NEW.lhs,NEW.lhs_att::text),(NEW.rhs,NEW.rhs_att::text)))<>2
    THEN RAISE EXCEPTION 'Both endpoint grants required'; END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION insight.bind_guide_edge() FROM PUBLIC;
CREATE TRIGGER require_endpoint_stamps AFTER INSERT ON insight.guide_link
    FOR EACH ROW EXECUTE FUNCTION insight.bind_guide_edge();

CREATE FUNCTION insight.retire_edge_references() RETURNS trigger LANGUAGE plpgsql
    SET search_path=pg_catalog AS $$
BEGIN
    INSERT INTO insight.guide_invalidated
        SELECT guide FROM insight.guide_link
        WHERE (lhs,lhs_att,rhs,rhs_att)=(OLD.lhs,OLD.lhs_att,OLD.rhs,OLD.rhs_att)
        ON CONFLICT DO NOTHING;
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION insight.retire_edge_references() FROM PUBLIC;
CREATE TRIGGER invalidate_linked_notes AFTER UPDATE OR DELETE ON insight.edge
    FOR EACH ROW EXECUTE FUNCTION insight.retire_edge_references();

CREATE OR REPLACE VIEW insight.current_reference WITH (security_barrier=true) AS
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
                WHERE l.guide=g.id AND e.lhs IS NULL)
 AND NOT EXISTS(SELECT FROM insight.guide_invalidated i WHERE i.guide=g.id)
 AND NOT EXISTS(SELECT FROM insight.guide_link l
                 CROSS JOIN LATERAL (VALUES (l.lhs,l.lhs_att),(l.rhs,l.rhs_att)) e(rel,att)
                 WHERE l.guide=g.id AND NOT EXISTS (
                    SELECT FROM insight.guide_binding b
                    WHERE (b.guide,b.relation,b.category,b.item)=(l.guide,e.rel,'column',e.att::text)));
