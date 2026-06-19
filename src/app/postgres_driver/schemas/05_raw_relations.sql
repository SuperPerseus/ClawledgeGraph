-- 原始关系表：从 raw_triples 去重提取，存向量
CREATE TABLE IF NOT EXISTS raw_relations (
    id          UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    name        TEXT        NOT NULL,
    vector      vector(2000),
    pipeline_id TEXT        NOT NULL REFERENCES pipeline_metadata(pipeline_id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (name, pipeline_id)
);
