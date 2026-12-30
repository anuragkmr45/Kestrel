-- Standalone synthetic warehouse. No publisher, configuration or DDL privileges for the API.
CREATE SCHEMA insight AUTHORIZATION k_warehouse_owner;
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA insight;
ALTER ROLE k_executor IN DATABASE kestrel_warehouse SET default_transaction_read_only=on;
SET LOCAL ROLE k_warehouse_owner;
SET LOCAL search_path=pg_catalog;
GRANT USAGE ON SCHEMA insight TO k_executor,k_results;

CREATE TABLE insight.epoch (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    revision uuid NOT NULL DEFAULT gen_random_uuid(),
    dirty boolean NOT NULL DEFAULT true,
    changed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
INSERT INTO insight.epoch DEFAULT VALUES;

-- One development database per authorized subject. Scope is checked again on every read.
CREATE TABLE insight.subject (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    tenant uuid NOT NULL, principal uuid NOT NULL, scope text NOT NULL,
    version uuid NOT NULL DEFAULT gen_random_uuid(),
    expires_at timestamptz NOT NULL,
    locale text NOT NULL, zone text NOT NULL,
    can_inspect boolean NOT NULL DEFAULT false
);
CREATE VIEW insight.current_scope WITH (security_barrier=true) AS
  SELECT s.version,s.expires_at,s.locale,s.zone,s.can_inspect,e.revision
  FROM insight.subject s CROSS JOIN insight.epoch e
  WHERE NOT e.dirty AND s.expires_at>clock_timestamp()
    AND s.tenant=nullif(current_setting('kestrel.tenant_id',true),'')::uuid
    AND s.principal=nullif(current_setting('kestrel.principal_id',true),'')::uuid
    AND s.scope=current_setting('kestrel.scope_ref',true);
GRANT SELECT ON insight.current_scope TO k_executor,k_results;

-- Register a synthetic namespace, then grant only the reviewed columns. Columns without
-- extra semantics get count only. A separate field policy authorizes other operations.
CREATE TABLE insight.domain (
    namespace oid PRIMARY KEY, label text NOT NULL CHECK(length(label) BETWEEN 1 AND 80),
    classification text NOT NULL CHECK(classification IN ('synthetic','masked')),
    enabled boolean NOT NULL DEFAULT true
);
CREATE TABLE insight.field (
    relation oid NOT NULL, att smallint NOT NULL,
    rules jsonb NOT NULL CHECK(jsonb_typeof(rules)='object' AND octet_length(rules::text)<=4096),
    PRIMARY KEY(relation,att)
);
CREATE TABLE insight.relationship (
    lhs oid NOT NULL, lhs_att smallint NOT NULL, rhs oid NOT NULL, rhs_att smallint NOT NULL,
    approved boolean NOT NULL, PRIMARY KEY(lhs,lhs_att,rhs,rhs_att)
);
CREATE TABLE insight.metric (
    relation oid NOT NULL, name text NOT NULL CHECK(length(name) BETWEEN 1 AND 128),
    version integer NOT NULL CHECK(version>0), certified boolean NOT NULL,
    definition jsonb NOT NULL CHECK(jsonb_typeof(definition)='object' AND octet_length(definition::text)<=4096),
    PRIMARY KEY(relation,name,version)
);
CREATE UNIQUE INDEX certified_version ON insight.metric(relation,name) WHERE certified;

CREATE TABLE insight.document (
    relation oid NOT NULL, category text NOT NULL CHECK(category IN ('table','column','metric')),
    item text NOT NULL, domain text NOT NULL,
    label text NOT NULL, words text NOT NULL CHECK(length(words)<=2048),
    detail jsonb NOT NULL,
    terms tsvector GENERATED ALWAYS AS (to_tsvector('english'::regconfig,words)) STORED,
    changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(relation,category,item)
);
CREATE INDEX exact_label ON insight.document(lower(label));
CREATE INDEX by_domain ON insight.document(domain,category,relation);
CREATE INDEX text_index ON insight.document USING gin(terms);
CREATE INDEX fuzzy_label ON insight.document USING gin(lower(label) insight.gin_trgm_ops);
CREATE TABLE insight.edge (
    lhs oid NOT NULL, lhs_att smallint NOT NULL, rhs oid NOT NULL, rhs_att smallint NOT NULL,
    kind text NOT NULL CHECK(kind IN ('one_one','many_one')), origin text NOT NULL,
    PRIMARY KEY(lhs,lhs_att,rhs,rhs_att)
);
CREATE INDEX inbound ON insight.edge(rhs);
ALTER TABLE insight.document ENABLE ROW LEVEL SECURITY;
ALTER TABLE insight.edge ENABLE ROW LEVEL SECURITY;
CREATE POLICY scoped_documents ON insight.document FOR SELECT USING(EXISTS (SELECT FROM insight.current_scope));
CREATE POLICY scoped_edges ON insight.edge FOR SELECT USING(EXISTS (SELECT FROM insight.current_scope));
GRANT SELECT ON insight.document,insight.edge TO k_executor,k_results;

-- A policy change or DDL invalidates every previous grant snapshot immediately. Rebuilding
-- the index is an operator action. Work in progress must recheck before publishing anything.
CREATE FUNCTION insight.withdraw() RETURNS trigger LANGUAGE plpgsql
    SET search_path=pg_catalog AS $$
BEGIN
    UPDATE insight.epoch SET dirty=true WHERE NOT dirty;
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION insight.withdraw() FROM PUBLIC;
CREATE TRIGGER withdraw AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON insight.domain
    FOR EACH STATEMENT EXECUTE FUNCTION insight.withdraw();
CREATE TRIGGER withdraw AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON insight.field
    FOR EACH STATEMENT EXECUTE FUNCTION insight.withdraw();
CREATE TRIGGER withdraw AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON insight.metric
    FOR EACH STATEMENT EXECUTE FUNCTION insight.withdraw();
CREATE TRIGGER withdraw AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON insight.relationship
    FOR EACH STATEMENT EXECUTE FUNCTION insight.withdraw();
CREATE TRIGGER withdraw AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON insight.subject
    FOR EACH STATEMENT EXECUTE FUNCTION insight.withdraw();

CREATE FUNCTION insight.invalidate_ddl() RETURNS event_trigger LANGUAGE plpgsql SECURITY DEFINER
    SET search_path=pg_catalog AS $$
BEGIN
    UPDATE insight.epoch SET dirty=true WHERE NOT dirty;
END $$;
REVOKE ALL ON FUNCTION insight.invalidate_ddl() FROM PUBLIC;
RESET ROLE;
CREATE EVENT TRIGGER refresh_required ON ddl_command_end EXECUTE FUNCTION insight.invalidate_ddl();
SET LOCAL ROLE k_warehouse_owner;
