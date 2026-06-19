-- 融合数据快照表：增量追加前备份 fused_entities / fused_relations，失败时恢复
CREATE TABLE IF NOT EXISTS fused_snapshots (
    id           UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    pipeline_id  TEXT        NOT NULL,
    batch_id     TEXT        NOT NULL,
    table_name   TEXT        NOT NULL,     -- 'fused_entities' | 'fused_relations'
    row_data     JSONB       NOT NULL,     -- 原始行的完整序列化（不含 vector）
    row_id       UUID        NOT NULL,     -- 原始行的 id（恢复时使用）
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_fused_snapshots_batch
    ON fused_snapshots (batch_id);
