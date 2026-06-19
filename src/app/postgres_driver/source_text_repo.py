"""source_texts 表操作"""

import logging
from typing import List
from uuid import UUID

from .base_repo import BaseRepo

logger = logging.getLogger(__name__)


class SourceTextRepo(BaseRepo):
    """来源文本表操作（无唯一约束，直接插入）"""

    TABLE = "source_texts"
    CONFLICT_COLUMNS = ()

    async def insert_one(self, pipeline_id: str, **fields) -> UUID:
        """直接插入，返回新行 UUID"""
        fields["pipeline_id"] = pipeline_id
        columns = list(fields.keys())
        placeholders = [f"${i + 1}" for i in range(len(columns))]
        values = [fields[c] for c in columns]

        sql = (
            f"INSERT INTO {self.TABLE} ({', '.join(columns)}) "
            f"VALUES ({', '.join(placeholders)}) "
            f"RETURNING id"
        )
        async with self._pool.acquire() as conn:
            return await conn.fetchval(sql, *values)

    async def insert_batch(self, pipeline_id: str, rows: List[dict]) -> List[UUID]:
        """批量插入，返回 UUID 列表"""
        if not rows:
            return []

        for row in rows:
            row["pipeline_id"] = pipeline_id

        columns = list(rows[0].keys())
        placeholders = [f"${i + 1}" for i in range(len(columns))]

        sql = (
            f"INSERT INTO {self.TABLE} ({', '.join(columns)}) "
            f"VALUES ({', '.join(placeholders)}) "
            f"RETURNING id"
        )

        result_ids: List[UUID] = []
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                for row in rows:
                    values = [row[c] for c in columns]
                    row_id = await conn.fetchval(sql, *values)
                    result_ids.append(row_id)

        return result_ids
