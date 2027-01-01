-- Synthetic searchable metadata. Trusted publisher runs as the existing NOLOGIN role.
BEGIN;
SET LOCAL search_path=pg_catalog,kestrel;
CREATE TABLE kestrel.catalogue_aliases (
    tenant_id uuid NOT NULL,
    catalogue_id uuid NOT NULL,
    alias text NOT NULL CHECK (alias = lower(btrim(alias)) AND length(alias) BETWEEN 1 AND 128),
    item_id uuid NOT NULL,
    revoked_at timestamptz,
    PRIMARY KEY (tenant_id,catalogue_id,alias,item_id),
    FOREIGN KEY (tenant_id,catalogue_id,item_id) REFERENCES catalogue_items
);
ALTER TABLE catalogue_aliases ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_only ON catalogue_aliases USING
    (tenant_id=nullif(current_setting('kestrel.tenant_id',true),'')::uuid);
GRANT SELECT ON catalogue_aliases TO k_worker,k_catalogue;
GRANT INSERT, UPDATE(revoked_at) ON catalogue_aliases TO k_catalogue;

-- Keep the normalized key on the protected row. Equality can then use the
-- index without evaluating lower(item_key) over invisible rows at query time.
ALTER TABLE catalogue_items ADD COLUMN search_key text
    GENERATED ALWAYS AS (lower(item_key)) STORED;
CREATE INDEX catalogue_exact ON catalogue_items
    (tenant_id,catalogue_id,search_key,access_key) WHERE revoked_at IS NULL;

CREATE POLICY active_version ON catalogue_releases AS RESTRICTIVE
    FOR SELECT TO k_worker USING (status='active');
CREATE POLICY current_item ON catalogue_items AS RESTRICTIVE
    FOR SELECT TO k_worker USING (
        revoked_at IS NULL AND access_key=current_setting('kestrel.scope_ref',true)
        AND EXISTS (SELECT 1 FROM catalogue_releases r
            WHERE (r.tenant_id,r.catalogue_id)=(catalogue_items.tenant_id,catalogue_items.catalogue_id))
    );
CREATE POLICY visible_alias ON catalogue_aliases AS RESTRICTIVE
    FOR SELECT TO k_worker USING (
        revoked_at IS NULL AND EXISTS (SELECT 1 FROM catalogue_items i
            WHERE (i.tenant_id,i.catalogue_id,i.item_id)=
                (catalogue_aliases.tenant_id,catalogue_aliases.catalogue_id,catalogue_aliases.item_id))
    );
CREATE POLICY visible_edge ON catalogue_links AS RESTRICTIVE
    FOR SELECT TO k_worker USING (
        EXISTS (SELECT 1 FROM catalogue_items i
            WHERE (i.tenant_id,i.catalogue_id,i.item_id)=
                (catalogue_links.tenant_id,catalogue_links.catalogue_id,catalogue_links.source_id))
        AND EXISTS (SELECT 1 FROM catalogue_items i
            WHERE (i.tenant_id,i.catalogue_id,i.item_id)=
                (catalogue_links.tenant_id,catalogue_links.catalogue_id,catalogue_links.target_id))
    );
COMMIT;
