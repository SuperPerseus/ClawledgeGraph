"""fused_entities 表操作（含 pgvector ANN 搜索）"""

import json
import logging
from typing import List, Optional
from uuid import UUID

from .base_repo import BaseRepo

logger = logging.getLogger(__name__)


class FusedEntityRepo(BaseRepo):
    """融合实体表操作，扩展 ANN 搜索与 cluster 合并"""

    TABLE = "fused_entities"
    CONFLICT_COLUMNS = ("name", "entity_type", "pipeline_id")

    async def upsert(
        self,
        pipeline_id: str,
        name: str,
        entity_type: str,
        vector: list,
        aliases: List[str] = None,
        original_entities: List[str] = None,
        properties: dict = None,
    ) -> UUID:
        """
        插入或更新融合实体（冲突时追加 aliases 和 original_entities）
        :return: 行 UUID
        """
        aliases = aliases or []
        original_entities = original_entities or []
        properties = properties or {}

        sql = (
            f"INSERT INTO {self.TABLE} "
            f"(name, entity_type, vector, aliases, original_entities, properties, pipeline_id) "
            f"VALUES ($1, $2, $3, $4, $5, $6, $7) "
            f"ON CONFLICT (name, entity_type, pipeline_id) DO UPDATE SET "
            f"  vector = EXCLUDED.vector, "
            f"  aliases = ARRAY(SELECT DISTINCT unnest("
            f"    {self.TABLE}.aliases || EXCLUDED.aliases"
            f"  )), "
            f"  original_entities = ARRAY(SELECT DISTINCT unnest("
            f"    {self.TABLE}.original_entities || EXCLUDED.original_entities"
            f"  )), "
            f"  properties = {self.TABLE}.properties || EXCLUDED.properties "
            f"RETURNING id"
        )
        async with self._pool.acquire() as conn:
            return await conn.fetchval(
                sql, name, entity_type, vector, aliases,
                original_entities, json.dumps(properties), pipeline_id
            )

    async def find_similar(
        self,
        query_vector: list,
        entity_type: Optional[str] = None,
        pipeline_id: str = "",
        k: int = 5,
        min_similarity: float = 0.0,
    ) -> List[dict]:
        """
        pgvector ANN 搜索：查找最相似的融合实体
        :param query_vector: 查询向量
        :param entity_type: 实体类型（可选，为 None 时不按类型过滤）
        :param pipeline_id: 流水线 ID
        :param k: 返回最多 k 个候选
        :param min_similarity: 最小余弦相似度阈值
        :return: [{"id": UUID, "name": str, "entity_type": str, "similarity": float}, ...]
        """
        # 动态构建 WHERE 条件
        conditions = [
            "pipeline_id = $2",
            "vector IS NOT NULL",
            "1.0 - (vector <=> $1::vector) >= $3",
        ]
        params = [query_vector, pipeline_id, min_similarity]

        if entity_type is not None:
            conditions.append(f"entity_type = ${len(params) + 1}")
            params.append(entity_type)

        params.append(k)
        limit_placeholder = f"${len(params)}"

        where_clause = " AND ".join(conditions)
        sql = (
            f"SELECT id, name, entity_type, aliases, original_entities, "
            f"  1.0 - (vector <=> $1::vector) AS similarity "
            f"FROM {self.TABLE} "
            f"WHERE {where_clause} "
            f"ORDER BY vector <=> $1::vector "
            f"LIMIT {limit_placeholder}"
        )
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(sql, *params)
            return [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "entity_type": row["entity_type"],
                    "aliases": list(row["aliases"]),
                    "original_entities": list(row["original_entities"]),
                    "similarity": row["similarity"],
                }
                for row in rows
            ]

    async def merge(self, keep_id: UUID, remove_id: UUID):
        """
        合并两个 cluster：将 remove 的信息并入 keep，并更新 fused_triples FK
        :param keep_id: 保留的实体 ID
        :param remove_id: 待移除的实体 ID
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                # 合并 aliases 和 original_entities
                await conn.execute(
                    f"UPDATE {self.TABLE} SET "
                    f"  aliases = ARRAY(SELECT DISTINCT unnest("
                    f"    {self.TABLE}.aliases || (SELECT aliases FROM {self.TABLE} WHERE id = $2)"
                    f"  )), "
                    f"  original_entities = ARRAY(SELECT DISTINCT unnest("
                    f"    {self.TABLE}.original_entities || "
                    f"    (SELECT original_entities FROM {self.TABLE} WHERE id = $2)"
                    f"  )) "
                    f"WHERE id = $1",
                    keep_id, remove_id
                )
                # 更新 fused_triples 的 FK 引用
                # 先删除会与 keep_id 产生 UNIQUE 冲突的重复行，再做 UPDATE
                await conn.execute(
                    """
                    DELETE FROM fused_triples r
                    WHERE r.head_entity_id = $2
                      AND EXISTS (
                        SELECT 1 FROM fused_triples k
                        WHERE k.head_entity_id = $1
                          AND k.raw_triple_id IS NOT DISTINCT FROM r.raw_triple_id
                          AND k.tail_entity_id = r.tail_entity_id
                          AND k.relation_id    = r.relation_id
                          AND k.pipeline_id    = r.pipeline_id
                      )
                    """,
                    keep_id, remove_id
                )
                await conn.execute(
                    "UPDATE fused_triples SET head_entity_id = $1 WHERE head_entity_id = $2",
                    keep_id, remove_id
                )
                await conn.execute(
                    """
                    DELETE FROM fused_triples r
                    WHERE r.tail_entity_id = $2
                      AND EXISTS (
                        SELECT 1 FROM fused_triples k
                        WHERE k.tail_entity_id = $1
                          AND k.raw_triple_id IS NOT DISTINCT FROM r.raw_triple_id
                          AND k.head_entity_id = r.head_entity_id
                          AND k.relation_id    = r.relation_id
                          AND k.pipeline_id    = r.pipeline_id
                      )
                    """,
                    keep_id, remove_id
                )
                await conn.execute(
                    "UPDATE fused_triples SET tail_entity_id = $1 WHERE tail_entity_id = $2",
                    keep_id, remove_id
                )
                # 删除被合并的实体
                await conn.execute(f"DELETE FROM {self.TABLE} WHERE id = $1", remove_id)
        logger.info("实体合并完成: %s ← %s", keep_id, remove_id)
