-- 融合实体表：cluster root，可重建
CREATE TABLE IF NOT EXISTS fused_entities (
    id                 UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    name               TEXT        NOT NULL,
    entity_type        TEXT        NOT NULL,
    vector             vector(2000),
    aliases            TEXT[]      NOT NULL DEFAULT '{}',
    original_entities  TEXT[]      NOT NULL DEFAULT '{}',
    properties         JSONB       NOT NULL DEFAULT '{}',
    pipeline_id        TEXT        NOT NULL REFERENCES pipeline_metadata(pipeline_id),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (name, entity_type, pipeline_id)
);

CREATE INDEX IF NOT EXISTS idx_fused_entities_lookup
    ON fused_entities (entity_type, pipeline_id);

CREATE INDEX IF NOT EXISTS idx_fused_entities_vector_hnsw
    ON fused_entities USING hnsw (vector vector_cosine_ops);
