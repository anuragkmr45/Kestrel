-- RLS keeps non-leakproof full-text and similarity operators above its barrier.
-- Index approved document keys by equality, then rerank only the bounded hits.
-- Nothing here derives from a transactional value or an unapproved column.
SET LOCAL ROLE k_warehouse_owner;
SET LOCAL search_path=pg_catalog;
CREATE TABLE insight.posting (
    term text NOT NULL, relation oid NOT NULL, category text NOT NULL, item text NOT NULL,
    PRIMARY KEY(term,relation,category,item)
);
CREATE INDEX posted_document ON insight.posting(relation,category,item);
ALTER TABLE insight.posting ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_postings ON insight.posting FOR SELECT
    USING (EXISTS (SELECT FROM insight.current_scope));
GRANT SELECT ON insight.posting TO k_executor,k_results;

CREATE FUNCTION insight.tokens(label text, terms tsvector) RETURNS text[]
    LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
    SET search_path=pg_catalog AS $$
    SELECT ARRAY['i:'||lower(label),'p:'||left(lower(label),3),'s:'||right(lower(label),3)]
        || ARRAY(SELECT 'w:'||lexeme FROM unnest(tsvector_to_array(terms)) lexeme
                 WHERE octet_length(lexeme)<=256)
$$;
REVOKE ALL ON FUNCTION insight.tokens(text,tsvector) FROM PUBLIC;

CREATE FUNCTION insight.reindex_documents() RETURNS trigger
    LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        DELETE FROM insight.posting p USING old_docs d
            WHERE (p.relation,p.category,p.item)=(d.relation,d.category,d.item);
    END IF;
    IF TG_OP <> 'DELETE' THEN
        INSERT INTO insight.posting
            SELECT unnest(insight.tokens(label,terms)),relation,category,item FROM new_docs;
    END IF;
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION insight.reindex_documents() FROM PUBLIC;
CREATE TRIGGER document_add AFTER INSERT ON insight.document
    REFERENCING NEW TABLE AS new_docs FOR EACH STATEMENT EXECUTE FUNCTION insight.reindex_documents();
CREATE TRIGGER document_change AFTER UPDATE ON insight.document
    REFERENCING NEW TABLE AS new_docs OLD TABLE AS old_docs
    FOR EACH STATEMENT EXECUTE FUNCTION insight.reindex_documents();
CREATE TRIGGER document_remove AFTER DELETE ON insight.document
    REFERENCING OLD TABLE AS old_docs FOR EACH STATEMENT EXECUTE FUNCTION insight.reindex_documents();

INSERT INTO insight.posting
    SELECT unnest(insight.tokens(label,terms)),relation,category,item FROM insight.document;
