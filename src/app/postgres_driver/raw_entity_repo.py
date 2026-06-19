"""raw_entities 表操作"""

import logging
from typing import Dict, List, Optional

from .base_repo import BaseRepo

logger = logging.getLogger(__name__)


class RawEntityRepo(BaseRepo):
    """原始实体表操作"""

    TABLE = "raw_entities"
    CONFLICT_COLUMNS = ("name", "entity_type", "pipeline_id")

    async def load_vectors(
        self,
        pipeline_id: str,
        entity_type: Optional[str] = None
    ) -> Dict[str, List[float]]:
        """
        加载实体向量映射
        :param pipeline_id: 流水线 ID
        :param entity_type: 可选，按实体类型过滤
        :return: {实体名: 向量} 字典
        """
        where = ["pipeline_id = $1", "vector IS NOT NULL"]
        params = [pipeline_id]
        if entity_type:
            where.append("entity_type = $2")
            params.append(entity_type)

        sql = f"SELECT name, vector FROM {self.TABLE} WHERE {' AND '.join(where)}"
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(sql, *params)
            return {row["name"]: list(row["vector"]) for row in rows}

    async def update_vector(self, pipeline_id: str, name: str, entity_type: str, vector: list):
        """更新单个实体的向量"""
        sql = (
            f"UPDATE {self.TABLE} SET vector = $4 "
            f"WHERE name = $1 AND entity_type = $2 AND pipeline_id = $3"
        )
        async with self._pool.acquire() as conn:
            await conn.execute(sql, name, entity_type, pipeline_id, vector)
