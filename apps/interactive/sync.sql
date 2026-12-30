-- Transaction-local publisher. Only inspect approved namespaces and granted columns.
-- PostgreSQL performs the diff. No fact row sampling, client-side scan or index rebuild.
SET LOCAL ROLE k_warehouse_owner;
SET LOCAL search_path=pg_catalog;
SET LOCAL work_mem='4MB';
SELECT pg_advisory_xact_lock(196023,58);
SELECT revision FROM insight.epoch FOR UPDATE;

DO $$
BEGIN
    IF EXISTS(SELECT FROM insight.topic WHERE approved GROUP BY relation HAVING count(*)>12)
    THEN RAISE EXCEPTION 'Narrow the published domain memberships'; END IF;
END $$;

WITH objects AS MATERIALIZED (
    SELECT r.oid AS relation,n.nspname AS schema_name,r.relname,
           d.label AS domain,d.classification,r.relrowsecurity,
           ARRAY(SELECT t.label FROM insight.topic t
                 WHERE t.approved AND t.relation=r.oid AND t.label<>d.label
                 ORDER BY t.label LIMIT 12) AS topics,
           CASE r.relkind WHEN 'v' THEN 'view' WHEN 'm' THEN 'materialized' ELSE 'table' END AS kind,
           left(coalesce(obj_description(r.oid,'pg_class'),''),200) AS description,
           CASE WHEN NOT r.relrowsecurity AND r.reltuples>=0 THEN r.reltuples::bigint END AS estimate
    FROM insight.domain d JOIN pg_namespace n ON n.oid=d.namespace
    JOIN pg_class r ON r.relnamespace=n.oid
    WHERE d.enabled AND has_schema_privilege('k_executor',n.oid,'USAGE')
      AND r.relkind IN ('r','p','v','m') AND r.relpersistence='p'
      AND NOT r.relispartition AND r.relispopulated AND r.relowner='k_warehouse_owner'::regrole
      AND n.nspname NOT IN ('insight','installation','information_schema','certified')
      AND n.nspname !~ '^pg_' AND r.relname !~ '[[:cntrl:]%]' AND n.nspname !~ '[[:cntrl:]%]'
), visible AS MATERIALIZED (
    SELECT o.relation,o.domain,a.attnum,a.attname,a.attnotnull,
           format_type(a.atttypid,a.atttypmod) AS sql_type,
           CASE WHEN t.typname IN ('int2','int4','int8') THEN 'integer'
                WHEN t.typname IN ('numeric','float4','float8') THEN 'number'
                WHEN t.typname IN ('varchar','bpchar','text') THEN 'text'
                WHEN t.typname='date' THEN 'date'
                WHEN t.typname IN ('timestamp','timestamptz') THEN 'timestamp'
                WHEN t.typname='bool' THEN 'boolean' ELSE 'other' END AS dtype,
           left(coalesce(col_description(o.relation,a.attnum),''),160) AS description,
           coalesce(f.rules,'{}'::jsonb) AS rules,
           CASE WHEN NOT o.relrowsecurity THEN s.null_frac END AS null_fraction,
           CASE WHEN NOT o.relrowsecurity THEN s.n_distinct END AS distinct_estimate
    FROM objects o JOIN pg_attribute a ON a.attrelid=o.relation
    JOIN pg_type t ON t.oid=a.atttypid AND t.typnamespace='pg_catalog'::regnamespace
    LEFT JOIN insight.field f ON (f.relation,f.att)=(o.relation,a.attnum)
    LEFT JOIN pg_stats s ON (s.schemaname,s.tablename,s.attname)=(o.schema_name,o.relname,a.attname)
        AND NOT s.inherited
    WHERE a.attnum>0 AND NOT a.attisdropped AND a.attname !~ '[[:cntrl:]%]'
      AND has_column_privilege('k_executor',o.relation,a.attnum,'SELECT')
      -- A label does not implement masking. Publish only reviewed synthetic fields.
      -- A database-side redacted projection needs its own grant in an approved namespace.
      AND o.classification='synthetic'
      AND coalesce(f.rules->>'classification',o.classification)='synthetic'
), attrs AS MATERIALIZED (
    SELECT a.* FROM visible a
    WHERE NOT (a.rules ? 'currency') OR EXISTS (
        SELECT FROM visible u WHERE u.relation=a.relation AND u.dtype='text'
          AND u.attname=a.rules->>'currency' AND NOT (u.rules ? 'currency')
    )
), keys AS (
    SELECT i.indrelid AS relation,i.indisprimary,i.indisunique,i.indnkeyatts,i.indnatts,
           array_agg(a.attname ORDER BY k.seq) AS fields
    FROM pg_index i
    CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(att,seq)
    JOIN attrs a ON (a.relation,a.attnum)=(i.indrelid,k.att)
    WHERE i.indisvalid AND i.indisready AND i.indpred IS NULL AND i.indexprs IS NULL
    GROUP BY i.indrelid,i.indexrelid,i.indisprimary,i.indisunique,i.indnkeyatts,i.indnatts
    HAVING count(*)=i.indnatts
), indices AS (
    SELECT relation, jsonb_agg(jsonb_build_object('fields',fields,'keys',indnkeyatts,
            'primary',indisprimary,'unique',indisunique) ORDER BY fields,indisprimary,indisunique,indnkeyatts) AS info
    FROM keys GROUP BY relation
), documents AS (
    SELECT o.relation,'table' AS category,'' AS item,o.domain,o.relname::text AS label,
        concat_ws(' ',o.domain,o.schema_name,replace(o.relname,'_',' '),o.description,
                  nullif(array_to_string(o.topics,' '),'')) AS words,
        jsonb_build_object('schema',o.schema_name,'kind',o.kind,'description',o.description,
            'classification',o.classification,'rls',o.relrowsecurity,'estimate',o.estimate,
            'indexes',coalesce(i.info,'[]'::jsonb)) ||
            CASE WHEN cardinality(o.topics)>0 THEN jsonb_build_object('topics',o.topics)
                 ELSE '{}'::jsonb END AS detail
    FROM objects o LEFT JOIN indices i USING(relation)
    WHERE EXISTS(SELECT FROM attrs a WHERE a.relation=o.relation)
    UNION ALL
    SELECT a.relation,'column',a.attnum::text,a.domain,a.attname,
        concat_ws(' ',replace(a.attname,'_',' '),a.description,a.rules->>'aliases'),
        jsonb_build_object('type',a.dtype,'sql_type',a.sql_type,'nullable',NOT a.attnotnull,
            'description',a.description,'rules',a.rules,'null_fraction',a.null_fraction,
            'distinct_estimate',a.distinct_estimate)
    FROM attrs a
    UNION ALL
    SELECT m.relation,'metric',m.name,o.domain,m.name,
        concat_ws(' ',replace(m.name,'_',' '),m.definition->>'description',m.definition->>'aliases'),
        m.definition||jsonb_build_object('version',m.version)
    FROM insight.metric m JOIN objects o USING(relation)
    WHERE m.certified AND EXISTS(SELECT FROM attrs a WHERE a.relation=m.relation)
      AND m.definition ?& ARRAY['description','requires','grain','operation','field',
                                 'unit','dimensions','timezone','calendar']
      AND m.definition->>'calendar'='gregorian'
      AND m.definition->>'operation' IN ('count','count_distinct','min','max','median','avg','sum','stddev')
      AND jsonb_typeof(m.definition->'requires')='array'
      AND jsonb_typeof(m.definition->'dimensions')='array'
      AND NOT EXISTS(SELECT FROM jsonb_array_elements_text(m.definition->'requires') k
          WHERE NOT EXISTS (SELECT FROM attrs a WHERE a.relation=m.relation AND a.attname=k.value))
      -- A certified expression must explicitly declare every column that can affect its result.
      AND NOT EXISTS (
          SELECT FROM (
            SELECT m.definition->>'field' AS col UNION ALL SELECT m.definition->>'subtract'
            UNION ALL SELECT m.definition->>'date' UNION ALL SELECT m.definition->>'currency'
            UNION ALL SELECT jsonb_object_keys(m.definition->'where')
            UNION ALL SELECT jsonb_object_keys(m.definition->'exclude')
          ) needed WHERE col IS NOT NULL AND NOT (m.definition->'requires' ? col)
      )
      AND EXISTS (
          SELECT FROM attrs a WHERE a.relation=m.relation AND a.attname=m.definition->>'field'
            AND coalesce(a.rules->'aggregates','["count"]'::jsonb) ? (m.definition->>'operation')
            AND (a.rules->>'currency') IS NOT DISTINCT FROM (m.definition->>'currency')
      )
), changed AS (
    INSERT INTO insight.document AS d(relation,category,item,domain,label,words,detail)
    SELECT * FROM documents
    ON CONFLICT (relation,category,item) DO UPDATE SET
        domain=excluded.domain,label=excluded.label,words=excluded.words,
        detail=excluded.detail,changed_at=clock_timestamp()
    WHERE (d.domain,d.label,d.words,d.detail) IS DISTINCT FROM
          (excluded.domain,excluded.label,excluded.words,excluded.detail)
    RETURNING 1
), removed AS (
    DELETE FROM insight.document d WHERE NOT EXISTS
        (SELECT FROM documents n WHERE (n.relation,n.category,n.item)=(d.relation,d.category,d.item))
    RETURNING 1
)
UPDATE insight.epoch SET dirty=true WHERE NOT dirty AND
    (EXISTS(SELECT FROM changed) OR EXISTS(SELECT FROM removed));

-- Exhibit a join only when both ends are visible, current and the target key is unique.
-- Composite and partial indexes never authorize a single-column aggregate join.
WITH unique_keys AS MATERIALIZED (
    SELECT indrelid AS relation,indkey[0] AS att FROM pg_index
    WHERE indisunique AND indisvalid AND indisready AND indimmediate
      AND indnkeyatts=1 AND indpred IS NULL AND indexprs IS NULL
), candidates AS (
    SELECT conrelid AS lhs,conkey[1] AS lhs_att,confrelid AS rhs,confkey[1] AS rhs_att,'declared' AS origin
    FROM pg_constraint WHERE contype='f' AND convalidated AND cardinality(conkey)=1
    UNION ALL
    SELECT lhs,lhs_att,rhs,rhs_att,'logical' FROM insight.relationship WHERE approved
), links AS MATERIALIZED (
    SELECT c.lhs,c.lhs_att,c.rhs,c.rhs_att,
       CASE WHEN EXISTS(SELECT FROM unique_keys k WHERE (k.relation,k.att)=(c.lhs,c.lhs_att))
         THEN 'one_one' ELSE 'many_one' END AS kind, min(c.origin) AS origin
    FROM candidates c
    JOIN insight.document a ON (a.relation,a.category,a.item)=(c.lhs,'column',c.lhs_att::text)
    JOIN insight.document b ON (b.relation,b.category,b.item)=(c.rhs,'column',c.rhs_att::text)
    WHERE c.lhs<>c.rhs AND a.detail->>'sql_type'=b.detail->>'sql_type'
      AND EXISTS(SELECT FROM unique_keys k WHERE (k.relation,k.att)=(c.rhs,c.rhs_att))
      AND NOT EXISTS(SELECT FROM insight.relationship r WHERE NOT r.approved
          AND (r.lhs,r.lhs_att,r.rhs,r.rhs_att)=(c.lhs,c.lhs_att,c.rhs,c.rhs_att))
    GROUP BY c.lhs,c.lhs_att,c.rhs,c.rhs_att
), changed AS (
    INSERT INTO insight.edge AS e SELECT * FROM links
    ON CONFLICT (lhs,lhs_att,rhs,rhs_att) DO UPDATE SET kind=excluded.kind,origin=excluded.origin
      WHERE (e.kind,e.origin) IS DISTINCT FROM (excluded.kind,excluded.origin)
    RETURNING 1
), removed AS (
    DELETE FROM insight.edge e WHERE NOT EXISTS
      (SELECT FROM links l WHERE (e.lhs,e.lhs_att,e.rhs,e.rhs_att)=(l.lhs,l.lhs_att,l.rhs,l.rhs_att))
    RETURNING 1
)
UPDATE insight.epoch SET dirty=true WHERE NOT dirty AND
    (EXISTS(SELECT FROM changed) OR EXISTS(SELECT FROM removed));
UPDATE insight.epoch SET revision=gen_random_uuid(),dirty=false,changed_at=clock_timestamp() WHERE dirty;
