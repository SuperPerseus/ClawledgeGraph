-- 融合三元组表：通过 UUID FK 引用融合实体和关系
CREATE TABLE IF NOT EXISTS fused_triples (
    id              UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    raw_triple_id   UUID        REFERENCES raw_triples(id),
    head_entity_id  UUID        NOT NULL REFERENCES fused_entities(id),
    tail_entity_id  UUID        NOT NULL REFERENCES fused_entities(id),
    relation_id     UUID        NOT NULL REFERENCES fused_relations(id),
    confidence      REAL        NOT NULL DEFAULT 1.0,
    pipeline_id     TEXT        NOT NULL REFERENCES pipeline_metadata(pipeline_id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (raw_triple_id, head_entity_id, tail_entity_id, relation_id, pipeline_id)
);

CREATE INDEX IF NOT EXISTS idx_fused_triples_pipeline
    ON fused_triples (pipeline_id);
CREATE INDEX IF NOT EXISTS idx_fused_triples_head
    ON fused_triples (head_entity_id);
CREATE INDEX IF NOT EXISTS idx_fused_triples_tail
    ON fused_triples (tail_entity_id);
CREATE INDEX IF NOT EXISTS idx_fused_triples_relation
    ON fused_triples (relation_id);

-- raw_triple_id 为 NULL 时，上方 UNIQUE 约束因 NULL != NULL 而失效
-- 此 partial index 补充覆盖该场景，防止重复插入
CREATE UNIQUE INDEX IF NOT EXISTS idx_fused_triples_dedup_null
    ON fused_triples (head_entity_id, tail_entity_id, relation_id, pipeline_id)
    WHERE raw_triple_id IS NULL;
