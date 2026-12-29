-- Install only after checking the K27 profile with two actors on a fresh tmpfs cluster.
BEGIN;
SET LOCAL search_path=pg_catalog, public;
SET LOCAL statement_timeout='2s';
CREATE SCHEMA qa_write AUTHORIZATION postgres;
REVOKE ALL ON SCHEMA qa_write FROM PUBLIC;
GRANT USAGE ON SCHEMA qa_write TO k_bi_meta,k_bi_review;
-- No dashboard, dataset, SQL Lab or other authority is added here.
INSERT INTO ab_permission_view_role(id,role_id,permission_view_id)
 SELECT -pv.id,r.id,pv.id FROM ab_role r,ab_permission_view pv
   JOIN ab_permission p ON p.id=pv.permission_id JOIN ab_view_menu v ON v.id=pv.view_menu_id
 WHERE r.name='KestrelIndia'
 AND (p.name,v.name) IN (('can_write','Chart'),('can_read','SecurityRestApi'));
-- Bind the entire reviewed assignment graph. Group membership is never allowed.
CREATE VIEW qa_write.authority WITH (security_barrier=true) AS
 SELECT u.id AS actor, t.id AS dataset,
     sha256(convert_to(jsonb_build_array(
       (SELECT jsonb_agg(jsonb_build_array(x.id,x.username,x.active,r.id,r.name,p.name,v.name)
                   ORDER BY x.id,r.id,p.name,v.name) FROM ab_user x JOIN ab_user_role ur ON ur.user_id=x.id
        JOIN ab_role r ON r.id=ur.role_id LEFT JOIN ab_permission_view_role pr ON pr.role_id=r.id
        LEFT JOIN ab_permission_view pv ON pv.id=pr.permission_view_id
        LEFT JOIN ab_permission p ON p.id=pv.permission_id LEFT JOIN ab_view_menu v ON v.id=pv.view_menu_id),
        t.uuid,t.id,t.table_name,t.schema,t.database_id,d.database_name,d.sqlalchemy_uri,
        coalesce(d.extra,''),t.filter_select_enabled
     )::text,'UTF8')) AS fingerprint
 FROM ab_user u CROSS JOIN tables t JOIN dbs d ON t.database_id=d.id
 WHERE u.username='kestrel_india' AND u.active AND (SELECT count(*) FROM ab_user)=2
   AND EXISTS(SELECT FROM ab_user WHERE username='kestrel_viewer' AND active)
   AND NOT EXISTS(SELECT FROM ab_user_group)
   AND NOT EXISTS(SELECT FROM ab_permission_view_role pr JOIN ab_role r ON pr.role_id=r.id AND r.name='Public')
   AND t.table_name='sales' AND t.schema='bi_fixture' AND t.catalog IS NULL AND coalesce(t.sql,'')=''
   AND (SELECT count(*) FROM tables)=1 AND (SELECT count(*) FROM dbs)=1
   AND (SELECT array_agg(user_id) FROM sqlatable_user WHERE table_id=t.id)=ARRAY[u.id]
   AND d.database_name='KestrelSynthetic' AND d.password IS NULL AND d.encrypted_extra IS NULL
   AND NOT (d.expose_in_sqllab OR d.allow_file_upload OR d.allow_dml OR d.allow_ctas OR d.allow_cvas OR d.impersonate_user);
CREATE TABLE qa_write.permit(
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), project text NOT NULL CHECK(project~'^kestrel-qa-[0-9a-f]{16}$'),
 marker uuid UNIQUE NOT NULL, digest text NOT NULL CHECK(digest~'^[a-f0-9]{64}$'),
 actor integer NOT NULL, dataset integer NOT NULL, fingerprint bytea NOT NULL,
 state text NOT NULL CHECK(state IN ('reserved','dispatching','unknown')),
 expires timestamptz NOT NULL DEFAULT clock_timestamp()+interval '3 minutes'
);
INSERT INTO qa_write.permit(project,marker,digest,actor,dataset,fingerprint,state)
  SELECT :'project',:'marker'::uuid,:'digest',actor,dataset,fingerprint,'reserved' FROM qa_write.authority
  WHERE actor=:'actor'::integer AND dataset=:'dataset'::integer;
-- The only writer function consumes the approved request before dispatch.
CREATE FUNCTION qa_write.consume(p_project text,p_actor integer,p_sha text)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
  WITH granted AS (
    UPDATE qa_write.permit o SET state='dispatching' FROM qa_write.authority a
    WHERE o.state='reserved' AND o.expires>clock_timestamp()
      AND (o.actor,o.dataset,o.fingerprint)=(a.actor,a.dataset,a.fingerprint)
      AND (o.project,o.actor,o.digest)=(p_project,p_actor,p_sha)
      AND NOT EXISTS(SELECT FROM public.slices s WHERE s.uuid=o.marker)
    RETURNING 1
  ) SELECT EXISTS(SELECT FROM granted)
$$;
REVOKE ALL ON FUNCTION qa_write.consume(text,integer,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION qa_write.consume(text,integer,text) TO k_bi_meta;
-- The operator cannot read session material. Lookup has no side effects and excludes stale grants.
CREATE VIEW qa_write.witness WITH (security_barrier=true) AS
 SELECT o.project,o.marker,o.digest,o.state,o.dataset,o.actor,s.id AS native,
      s.datasource_id=o.dataset AND s.datasource_type='table' AND s.created_by_fk=o.actor
      AND NOT coalesce(s.is_managed_externally,false)
      AND (SELECT array_agg(user_id) FROM slice_user WHERE slice_id=s.id)=ARRAY[o.actor]
      AND NOT EXISTS(SELECT FROM dashboard_slices WHERE slice_id=s.id)
      AND NOT EXISTS(SELECT FROM dashboards)
      AS private
 FROM qa_write.permit o JOIN qa_write.authority a USING(actor,dataset,fingerprint)
 LEFT JOIN slices s ON s.uuid=o.marker WHERE o.expires>clock_timestamp();
GRANT SELECT ON qa_write.witness TO k_bi_review;
COMMIT;
SELECT count(*) FROM qa_write.permit WHERE state='reserved';
