"""fused_relations 表操作（含 pgvector ANN 搜索）"""

import logging
from typing import List, Optional
from uuid import UUID

from .base_repo import BaseRepo

logger = logging.getLogger(__name__)


class FusedRelationRepo(BaseRepo):
    """融合关系表操作，扩展 ANN 搜索"""

    TABLE = "fused_relations"
    CONFLICT_COLUMNS = ("name", "pipeline_id")

    async def upsert(
        self,
        pipeline_id: str,
        name: str,
        vector: list,
        aliases: List[str] = None,
        original_relations: List[str] = None,
    ) -> UUID:
        """
        插入或更新融合关系（冲突时追加 aliases 和 original_relations）
        :return: 行 UUID
        """
        aliases = aliases or []
        original_relations = original_relations or []

        sql = (
            f"INSERT INTO {self.TABLE} "
            f"(name, vector, aliases, original_relations, pipeline_id) "
            f"VALUES ($1, $2, $3, $4, $5) "
            f"ON CONFLICT (name, pipeline_id) DO UPDATE SET "
            f"  vector = EXCLUDED.vector, "
            f"  aliases = ARRAY(SELECT DISTINCT unnest("
            f"    {self.TABLE}.aliases || EXCLUDED.aliases"
            f"  )), "
            f"  original_relations = ARRAY(SELECT DISTINCT unnest("
            f"    {self.TABLE}.original_relations || EXCLUDED.original_relations"
            f"  )) "
            f"RETURNING id"
        )
        async with self._pool.acquire() as conn:
            return await conn.fetchval(
                sql, name, vector, aliases, original_relations, pipeline_id
            )

    async def find_similar(
        self,
        query_vector: list,
        pipeline_id: str,
        k: int = 5,
        min_similarity: float = 0.0,
    ) -> List[dict]:
        """
        pgvector ANN 搜索：查找最相似的融合关系
        :param query_vector: 查询向量
        :param pipeline_id: 流水线 ID
        :param k: 返回最多 k 个候选
        :param min_similarity: 最小余弦相似度阈值
        :return: [{"id": UUID, "name": str, "similarity": float}, ...]
        """
        sql = (
            f"SELECT id, name, aliases, original_relations, "
            f"  1.0 - (vector <=> $1::vector) AS similarity "
            f"FROM {self.TABLE} "
            f"WHERE pipeline_id = $2 "
            f"  AND vector IS NOT NULL "
            f"  AND 1.0 - (vector <=> $1::vector) >= $3 "
            f"ORDER BY vector <=> $1::vector "
            f"LIMIT $4"
        )
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(sql, query_vector, pipeline_id, min_similarity, k)
            return [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "aliases": list(row["aliases"]),
                    "original_relations": list(row["original_relations"]),
                    "similarity": row["similarity"],
                }
                for row in rows
            ]
