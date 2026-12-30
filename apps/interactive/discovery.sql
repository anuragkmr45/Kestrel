-- Additive catalogue revision. A topic may span namespaces, but never grants access.
SET LOCAL ROLE k_warehouse_owner;
SET LOCAL search_path=pg_catalog;

CREATE TABLE insight.topic (
    relation oid NOT NULL,
    label text NOT NULL CHECK(length(label) BETWEEN 1 AND 80 AND label !~ '[[:cntrl:]]'),
    approved boolean NOT NULL DEFAULT false,
    PRIMARY KEY (relation,label)
);
-- Publication refuses an overfull association set instead of losing extra labels.
CREATE TRIGGER withdraw AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON insight.topic
    FOR EACH STATEMENT EXECUTE FUNCTION insight.withdraw();

-- Only metadata already published through document RLS is projected to the reader.
CREATE VIEW insight.membership WITH (security_invoker=true,security_barrier=true) AS
    SELECT relation,domain FROM insight.document WHERE category='table'
    UNION ALL
    SELECT d.relation,extra.domain FROM insight.document d
    CROSS JOIN LATERAL jsonb_array_elements_text(d.detail->'topics') AS extra(domain)
    WHERE d.category='table' AND extra.domain<>d.domain;
GRANT SELECT ON insight.membership TO k_executor,k_results;

-- Qualified identifiers keep their own key so common names cannot exhaust a shortlist.
-- The existing change and delete triggers remove old postings. The added triggers
-- run after document_add and document_change in PostgreSQL trigger name order.
CREATE FUNCTION insight.qualified_keys() RETURNS trigger LANGUAGE plpgsql
    SET search_path=pg_catalog AS $$
BEGIN
    INSERT INTO insight.posting (term,relation,category,item)
        SELECT 'q:'||lower((detail->>'schema')||'.'||label),relation,category,item
        FROM new_docs WHERE category='table';
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION insight.qualified_keys() FROM PUBLIC;
CREATE TRIGGER qualified_add AFTER INSERT ON insight.document
    REFERENCING NEW TABLE AS new_docs FOR EACH STATEMENT EXECUTE FUNCTION insight.qualified_keys();
CREATE TRIGGER qualified_change AFTER UPDATE ON insight.document
    REFERENCING NEW TABLE AS new_docs FOR EACH STATEMENT EXECUTE FUNCTION insight.qualified_keys();
INSERT INTO insight.posting(term,relation,category,item)
    SELECT 'q:'||lower((detail->>'schema')||'.'||label),relation,category,item
    FROM insight.document WHERE category='table';
CREATE INDEX document_metrics ON insight.document(relation,item) WHERE category='metric';
