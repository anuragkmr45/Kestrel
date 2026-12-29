-- Applied by the operator on a new, independently checked synthetic Superset 6.1.0 store.
BEGIN;
SET LOCAL search_path=pg_catalog,public;
SET LOCAL statement_timeout='3s';
CREATE SCHEMA qa_write AUTHORIZATION postgres;
REVOKE ALL ON SCHEMA qa_write FROM PUBLIC;
GRANT USAGE ON SCHEMA qa_write TO k_bi_meta,k_bi_review;
INSERT INTO ab_permission_view_role(id,role_id,permission_view_id)
 SELECT -pv.id,r.id,pv.id FROM ab_role r,ab_permission_view pv
   JOIN ab_permission p ON p.id=pv.permission_id JOIN ab_view_menu v ON v.id=pv.view_menu_id
 WHERE (r.name='KestrelIndia' AND (p.name,v.name) IN
   (('can_write','Chart'),('can_read','SecurityRestApi'),('can_write','Dashboard')))
    OR (r.name='KestrelRead' AND (p.name,v.name)=('can_read','Dashboard'));
-- INSERT REVIEWED AUTHORITY VIEW
CREATE TABLE qa_write.registration AS
   SELECT a.*,:'ranked'::uuid AS ranked,:'fixed'::uuid AS fixed FROM qa_write.authority a;
ALTER TABLE qa_write.registration ADD PRIMARY KEY (instance);
CREATE VIEW qa_write.active WITH (security_barrier=true) AS
   SELECT a.actor,a.dataset,a.instance,encode(a.fingerprint,'hex') AS source,r.ranked,r.fixed FROM qa_write.authority a
     JOIN qa_write.registration r USING(instance,actor,dataset,fingerprint);
CREATE TABLE qa_write.commands(
   marker uuid PRIMARY KEY, step text NOT NULL CHECK (step IN ('chart_bar','chart_table','draft','layout')),
   digest text NOT NULL CHECK(digest~'^[a-f0-9]{64}$'),target uuid NOT NULL,
   created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
   CHECK((target=marker)=(step<>'layout'))
);
CREATE UNIQUE INDEX one_layout ON qa_write.commands(target) WHERE step='layout';
-- Independent, bounded metadata only. No login, JWT, SQL or connection strings.
CREATE VIEW qa_write.witness WITH (security_barrier=true) AS
 SELECT o.marker,o.step,o.digest,o.target,s.id AS native,
   s.datasource_id=a.dataset AND s.datasource_type='table' AND s.created_by_fk=a.actor
   AND NOT coalesce(s.is_managed_externally,false) AND coalesce(s.external_url,'')=''
   AND (SELECT array_agg(user_id) FROM slice_user WHERE slice_id=s.id)=ARRAY[a.actor] AS private,
   ARRAY(SELECT dashboard_id FROM dashboard_slices WHERE slice_id=s.id ORDER BY dashboard_id LIMIT 2) AS links,
   encode(sha256(convert_to(jsonb_build_array(s.id,s.uuid,s.slice_name,s.viz_type,s.description,
     s.params,s.query_context,s.datasource_id,s.datasource_type,s.changed_on,s.changed_by_fk)::text,'UTF8')),'hex') AS version
 FROM qa_write.commands o JOIN slices s ON s.uuid=o.target CROSS JOIN qa_write.active a
 WHERE o.step IN ('chart_bar','chart_table')
 UNION ALL
 SELECT o.marker,o.step,o.digest,o.target,d.id,
   d.created_by_fk=a.actor AND d.published IS FALSE AND NOT coalesce(d.is_managed_externally,false)
   AND coalesce(d.external_url,'')='' AND coalesce(d.css,'')=''
   AND NOT EXISTS(SELECT FROM dashboard_roles dr WHERE dr.dashboard_id=d.id)
   AND NOT EXISTS(SELECT FROM embedded_dashboards ed WHERE ed.dashboard_id=d.id)
   AND (SELECT array_agg(user_id) FROM dashboard_user WHERE dashboard_id=d.id)=ARRAY[a.actor],
   ARRAY(SELECT slice_id FROM dashboard_slices WHERE dashboard_id=d.id ORDER BY slice_id LIMIT 3),
   encode(sha256(convert_to(jsonb_build_array(d.id,d.uuid,d.dashboard_title,d.slug,d.position_json,
     d.json_metadata,d.theme_id,d.changed_on,d.changed_by_fk)::text,'UTF8')),'hex')
 FROM qa_write.commands o JOIN dashboards d ON d.uuid=o.target CROSS JOIN qa_write.active a
 WHERE o.step IN ('draft','layout');
GRANT SELECT ON qa_write.active,qa_write.witness TO k_bi_review;
-- A valid JWT is insufficient after role, membership or dataset changes.
-- The web identity can check the registration but cannot read or recreate it.
CREATE FUNCTION qa_write.read_allowed() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
 SELECT EXISTS(SELECT FROM qa_write.active)
   AND NOT EXISTS(SELECT FROM qa_write.witness WHERE private IS NOT TRUE)
$$;
REVOKE ALL ON FUNCTION qa_write.read_allowed() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION qa_write.read_allowed() TO k_bi_meta;
CREATE FUNCTION qa_write.authorize(p_actor integer,p_source text,p_id uuid,p_step text,p_digest text,p_target uuid,p_native integer,p_previous text)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
  WITH accepted AS (
    INSERT INTO qa_write.commands(marker,step,digest,target)
    SELECT p_id,p_step,p_digest,p_target FROM qa_write.active a
    WHERE a.actor=p_actor AND a.source=p_source AND (
       (p_step IN ('chart_bar','chart_table') AND NOT EXISTS(SELECT FROM public.slices s WHERE s.uuid=p_id))
       OR (p_step='draft' AND NOT EXISTS(SELECT FROM public.dashboards d WHERE d.uuid=p_id))
       OR (p_step='layout' AND EXISTS(
          SELECT FROM qa_write.witness w WHERE w.marker=p_target AND w.native=p_native AND w.step='draft'
            AND w.private AND cardinality(w.links)=0 AND w.version=p_previous))
    )
    ON CONFLICT DO NOTHING RETURNING 1
  ) SELECT EXISTS(SELECT FROM accepted)
$$;
REVOKE ALL ON FUNCTION qa_write.authorize(integer,text,uuid,text,text,uuid,integer,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION qa_write.authorize(integer,text,uuid,text,text,uuid,integer,text) TO k_bi_meta;

COMMIT;
SELECT count(*) FROM qa_write.active;
