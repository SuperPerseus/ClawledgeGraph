-- 融合关系表：cluster root，可重建
CREATE TABLE IF NOT EXISTS fused_relations (
    id                 UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    name               TEXT        NOT NULL,
    vector             vector(2000),
    aliases            TEXT[]      NOT NULL DEFAULT '{}',
    original_relations TEXT[]      NOT NULL DEFAULT '{}',
    pipeline_id        TEXT        NOT NULL REFERENCES pipeline_metadata(pipeline_id),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (name, pipeline_id)
);

CREATE INDEX IF NOT EXISTS idx_fused_relations_vector_hnsw
ON fused_relations
USING hnsw (vector vector_cosine_ops);