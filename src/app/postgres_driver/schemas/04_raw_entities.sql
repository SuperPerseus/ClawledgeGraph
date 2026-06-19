-- 原始实体表：从 raw_triples 去重提取，存向量避免重复向量化
CREATE TABLE IF NOT EXISTS raw_entities (
    id          UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    name        TEXT        NOT NULL,
    entity_type TEXT        NOT NULL,
    vector      vector(2000),
    pipeline_id TEXT        NOT NULL REFERENCES pipeline_metadata(pipeline_id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (name, entity_type, pipeline_id)
);

CREATE INDEX IF NOT EXISTS idx_raw_entities_lookup
    ON raw_entities (entity_type, pipeline_id);
