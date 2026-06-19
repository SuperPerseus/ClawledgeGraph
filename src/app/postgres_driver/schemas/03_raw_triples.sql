-- 原始三元组表：append-only，不可变数据源
CREATE TABLE IF NOT EXISTS raw_triples (
    id          UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    head        TEXT        NOT NULL,
    head_type   TEXT        NOT NULL,
    relation    TEXT        NOT NULL,
    tail        TEXT        NOT NULL,
    tail_type   TEXT        NOT NULL,
    confidence  REAL        NOT NULL DEFAULT 1.0,
    source_id   UUID        REFERENCES source_texts(id),
    pipeline_id TEXT        NOT NULL REFERENCES pipeline_metadata(pipeline_id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (head, head_type, relation, tail, tail_type, confidence, source_id, pipeline_id)
);

CREATE INDEX IF NOT EXISTS idx_raw_triples_pipeline
    ON raw_triples (pipeline_id);
CREATE INDEX IF NOT EXISTS idx_raw_triples_source
    ON raw_triples (source_id);
