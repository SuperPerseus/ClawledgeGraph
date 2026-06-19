-- 流水线元数据表：记录向量维度、模型名等配置
CREATE TABLE IF NOT EXISTS pipeline_metadata (
    pipeline_id         TEXT        PRIMARY KEY,
    alias               TEXT,
    embedding_model     TEXT        NOT NULL,
    vector_dim          INT         NOT NULL,
    similarity_threshold REAL       NOT NULL DEFAULT 0.8,
    status              TEXT        NOT NULL DEFAULT 'running',
    config              JSONB       NOT NULL DEFAULT '{}',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
