-- 来源文本表：存储原始语料
CREATE TABLE IF NOT EXISTS source_texts (
    id          UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    content     TEXT        NOT NULL,
    pipeline_id TEXT        NOT NULL REFERENCES pipeline_metadata(pipeline_id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_source_texts_pipeline
    ON source_texts (pipeline_id);
