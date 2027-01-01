-- A separate observer can verify the two-account lab without reading login or database secrets.
BEGIN;
SET LOCAL search_path=pg_catalog;
CREATE SCHEMA IF NOT EXISTS bi_review AUTHORIZATION postgres;
REVOKE ALL ON SCHEMA bi_review FROM PUBLIC;
CREATE OR REPLACE VIEW bi_review.ab_user AS SELECT id,username,active FROM public.ab_user;
CREATE OR REPLACE VIEW bi_review.ab_user_group AS SELECT user_id FROM public.ab_user_group;
CREATE OR REPLACE VIEW bi_review.ab_user_role AS SELECT user_id,role_id FROM public.ab_user_role;
CREATE OR REPLACE VIEW bi_review.ab_role AS SELECT id,name FROM public.ab_role;
CREATE OR REPLACE VIEW bi_review.ab_permission_view_role AS SELECT role_id,permission_view_id FROM public.ab_permission_view_role;
CREATE OR REPLACE VIEW bi_review.ab_permission_view AS SELECT id,permission_id,view_menu_id FROM public.ab_permission_view;
CREATE OR REPLACE VIEW bi_review.ab_permission AS SELECT id,name FROM public.ab_permission;
CREATE OR REPLACE VIEW bi_review.ab_view_menu AS SELECT id,name FROM public.ab_view_menu;
CREATE OR REPLACE VIEW bi_review.sqlatable_user AS SELECT user_id,table_id FROM public.sqlatable_user;
CREATE OR REPLACE VIEW bi_review.slice_user AS SELECT user_id,slice_id FROM public.slice_user;
CREATE OR REPLACE VIEW bi_review.tables AS SELECT id,database_id,table_name,schema,catalog,
    CASE WHEN coalesce(sql,'')='' THEN '' ELSE 'blocked' END AS sql FROM public.tables;
CREATE OR REPLACE VIEW bi_review.slices AS SELECT id,datasource_id,datasource_type,viz_type FROM public.slices;
CREATE OR REPLACE VIEW bi_review.dbs WITH (security_barrier=true) AS
    SELECT id,database_name,expose_in_sqllab,allow_file_upload,allow_dml,allow_ctas,allow_cvas,impersonate_user,
        NULL::text AS password,NULL::text AS encrypted_extra,'{"engine_params":{}}'::text AS extra,sqlalchemy_uri
    FROM public.dbs WHERE encrypted_extra IS NULL AND password IS NULL AND extra::jsonb->'engine_params'='{}'
      AND sqlalchemy_uri LIKE 'postgresql+psycopg2://k_bi_reader@/kestrel_warehouse?%'
      AND database_name='KestrelSynthetic';
GRANT USAGE ON SCHEMA bi_review TO k_bi_review;
GRANT SELECT ON ALL TABLES IN SCHEMA bi_review TO k_bi_review;
ALTER ROLE k_bi_review SET search_path=pg_catalog,bi_review;
ALTER ROLE k_bi_review SET statement_timeout='2s';
COMMIT;
