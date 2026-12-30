-- Only reviewed labels and aliases from published, filterable text columns.
-- Do not index private member parameters, transaction values or free-text notes.
SET LOCAL ROLE k_warehouse_owner;
SET LOCAL search_path=pg_catalog;

CREATE FUNCTION insight.member_terms(detail jsonb) RETURNS text[]
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE SET search_path=pg_catalog AS $$
    WITH rules AS (
        SELECT detail->'rules' AS r WHERE detail->>'type'='text'
          AND jsonb_typeof(detail->'rules'->'roles')='array'
          AND detail->'rules'->'roles' ? 'filter'
    ), members AS (
        SELECT item FROM rules, LATERAL jsonb_array_elements(
            CASE WHEN jsonb_typeof(r->'members')='array' THEN r->'members' ELSE '[]' END
        ) m(item) WHERE jsonb_typeof(item)='object'
          AND jsonb_typeof(item->'name')='string' AND jsonb_typeof(item->'value')='string'
    ), labels AS (
        SELECT label FROM rules, LATERAL jsonb_array_elements(
            CASE WHEN jsonb_typeof(r->'values')='array' THEN r->'values' ELSE '[]' END
        ) v(label)
        UNION ALL SELECT item->'name' FROM members
        UNION ALL SELECT label FROM members, LATERAL jsonb_array_elements(
            CASE WHEN jsonb_typeof(item->'aliases')='array' THEN item->'aliases' ELSE '[]' END
        ) a(label)
    ), names AS (
        SELECT btrim(regexp_replace(lower(replace(normalize(label #>> '{}',NFKC),'_',' ')),
                           '[[:space:]]+',' ','g')) AS name FROM labels
        WHERE jsonb_typeof(label)='string' AND length(label #>> '{}') BETWEEN 1 AND 80
    )
    SELECT ARRAY(SELECT DISTINCT 'v:'||name FROM names WHERE length(name) BETWEEN 1 AND 80)
$$;
REVOKE ALL ON FUNCTION insight.member_terms(jsonb) FROM PUBLIC;

-- The original reindex trigger removes all previous document keys, including
-- v: keys. These statement triggers run after document_add/document_change.
CREATE FUNCTION insight.post_members() RETURNS trigger
    LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    INSERT INTO insight.posting(term,relation,category,item)
        SELECT unnest(insight.member_terms(detail)),relation,category,item FROM new_docs
        WHERE category='column' AND (detail->'rules') ?| ARRAY['values','members'];
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION insight.post_members() FROM PUBLIC;
CREATE TRIGGER document_values_add AFTER INSERT ON insight.document
    REFERENCING NEW TABLE AS new_docs FOR EACH STATEMENT EXECUTE FUNCTION insight.post_members();
CREATE TRIGGER document_values_change AFTER UPDATE ON insight.document
    REFERENCING NEW TABLE AS new_docs FOR EACH STATEMENT EXECUTE FUNCTION insight.post_members();

INSERT INTO insight.posting(term,relation,category,item)
    SELECT unnest(insight.member_terms(detail)),relation,category,item FROM insight.document
    WHERE category='column' AND (detail->'rules') ?| ARRAY['values','members'];
