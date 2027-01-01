-- Bind the entire reviewed assignment graph. Group membership is never allowed.
CREATE VIEW qa_write.authority WITH (security_barrier=true) AS
 SELECT u.id AS actor, t.id AS dataset,d.uuid AS instance,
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
