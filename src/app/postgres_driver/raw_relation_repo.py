"""raw_relations 表操作"""

import logging
from typing import Dict, List

from .base_repo import BaseRepo

logger = logging.getLogger(__name__)


class RawRelationRepo(BaseRepo):
    """原始关系表操作"""

    TABLE = "raw_relations"
    CONFLICT_COLUMNS = ("name", "pipeline_id")

    async def load_vectors(self, pipeline_id: str) -> Dict[str, List[float]]:
        """
        加载关系向量映射
        :return: {关系名: 向量} 字典
        """
        sql = (
            f"SELECT name, vector FROM {self.TABLE} "
            f"WHERE pipeline_id = $1 AND vector IS NOT NULL"
        )
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(sql, pipeline_id)
            return {row["name"]: list(row["vector"]) for row in rows}

    async def update_vector(self, pipeline_id: str, name: str, vector: list):
        """更新单个关系的向量"""
        sql = (
            f"UPDATE {self.TABLE} SET vector = $3 "
            f"WHERE name = $1 AND pipeline_id = $2"
        )
        async with self._pool.acquire() as conn:
            await conn.execute(sql, name, pipeline_id, vector)
