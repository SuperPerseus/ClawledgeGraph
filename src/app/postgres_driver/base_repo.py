"""数据表操作公共基类，提供通用 CRUD + ON CONFLICT 去重写入"""

import logging
from typing import List, Optional, Any
from uuid import UUID

import asyncpg

logger = logging.getLogger(__name__)


class BaseRepo:
    """
    数据表操作公共基类。
    子类必须覆盖 TABLE 和 CONFLICT_COLUMNS。
    所有写入均使用 ON CONFLICT DO NOTHING 实现去重。
    """

    TABLE: str = ""
    CONFLICT_COLUMNS: tuple = ()

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    # ---- 通用读取 ----

    async def load(self, pipeline_id: str, **filters) -> List[asyncpg.Record]:
        """
        按 pipeline_id 加载全部行，支持额外 WHERE 过滤
        :param pipeline_id: 流水线 ID
        :param filters: 额外过滤条件（列名=值）
        :return: 记录列表
        """
        where = ["pipeline_id = $1"]
        params: List[Any] = [pipeline_id]
        idx = 2
        for col, val in filters.items():
            where.append(f"{col} = ${idx}")
            params.append(val)
            idx += 1

        sql = f"SELECT * FROM {self.TABLE} WHERE {' AND '.join(where)}"
        async with self._pool.acquire() as conn:
            return await conn.fetch(sql, *params)

    async def get_by_id(self, row_id: UUID) -> Optional[asyncpg.Record]:
        """按 UUID 主键查单行"""
        sql = f"SELECT * FROM {self.TABLE} WHERE id = $1"
        async with self._pool.acquire() as conn:
            return await conn.fetchrow(sql, row_id)

    async def count(self, pipeline_id: str) -> int:
        """统计指定 pipeline 的行数"""
        sql = f"SELECT COUNT(*) FROM {self.TABLE} WHERE pipeline_id = $1"
        async with self._pool.acquire() as conn:
            return await conn.fetchval(sql, pipeline_id)

    # ---- 通用去重写入 ----

    async def insert_one(self, pipeline_id: str, **fields) -> UUID:
        """
        插入单行，冲突时返回已有行的 ID。
        :param pipeline_id: 流水线 ID
        :param fields: 业务字段
        :return: 行 UUID（新插入或已存在的）
        """
        fields["pipeline_id"] = pipeline_id
        columns = list(fields.keys())
        placeholders = [f"${i + 1}" for i in range(len(columns))]
        values = [fields[c] for c in columns]

        insert_sql = (
            f"INSERT INTO {self.TABLE} ({', '.join(columns)}) "
            f"VALUES ({', '.join(placeholders)}) "
            f"ON CONFLICT ({', '.join(self.CONFLICT_COLUMNS)}) DO NOTHING "
            f"RETURNING id"
        )

        async with self._pool.acquire() as conn:
            row_id = await conn.fetchval(insert_sql, *values)
            if row_id is not None:
                return row_id

            # 冲突：查询已有行的 ID
            return await self._select_existing_id(conn, fields)

    async def insert_batch(self, pipeline_id: str, rows: List[dict]) -> List[UUID]:
        """
        批量去重写入，返回每行的 UUID。
        :param pipeline_id: 流水线 ID
        :param rows: 字典列表，每个字典为一行的业务字段
        :return: UUID 列表（与 rows 等长）
        """
        if not rows:
            return []

        # 统一注入 pipeline_id
        for row in rows:
            row["pipeline_id"] = pipeline_id

        columns = list(rows[0].keys())
        placeholders = [f"${i + 1}" for i in range(len(columns))]

        insert_sql = (
            f"INSERT INTO {self.TABLE} ({', '.join(columns)}) "
            f"VALUES ({', '.join(placeholders)}) "
            f"ON CONFLICT ({', '.join(self.CONFLICT_COLUMNS)}) DO NOTHING "
            f"RETURNING id"
        )

        result_ids: List[UUID] = []
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                for row in rows:
                    values = [row[c] for c in columns]
                    row_id = await conn.fetchval(insert_sql, *values)
                    if row_id is None:
                        row_id = await self._select_existing_id(conn, row)
                    result_ids.append(row_id)

        return result_ids

    # ---- 通用删除 ----

    async def delete_by_pipeline(self, pipeline_id: str) -> int:
        """
        删除指定 pipeline 的全部行
        :return: 删除行数
        """
        sql = f"DELETE FROM {self.TABLE} WHERE pipeline_id = $1"
        async with self._pool.acquire() as conn:
            result = await conn.execute(sql, pipeline_id)
            count = int(result.split()[-1])
            logger.info("从 %s 删除 %d 行 (pipeline: %s)", self.TABLE, count, pipeline_id)
            return count

    async def delete_by_batch(self, batch_id: str) -> int:
        """
        按 batch_id 删除行（用于增量追加回滚）
        :return: 删除行数
        """
        sql = f"DELETE FROM {self.TABLE} WHERE batch_id = $1"
        async with self._pool.acquire() as conn:
            result = await conn.execute(sql, batch_id)
            count = int(result.split()[-1])
            logger.info("从 %s 删除 %d 行 (batch: %s)", self.TABLE, count, batch_id)
            return count

    async def delete_by_id(self, row_id: UUID) -> bool:
        """按 UUID 删除单行"""
        sql = f"DELETE FROM {self.TABLE} WHERE id = $1"
        async with self._pool.acquire() as conn:
            result = await conn.execute(sql, row_id)
            return int(result.split()[-1]) > 0

    # ---- 内部工具 ----

    async def _select_existing_id(self, conn: asyncpg.Connection, fields: dict) -> UUID:
        """
        根据 CONFLICT_COLUMNS 查询已存在行的 ID
        :param conn: 数据库连接
        :param fields: 包含冲突列值的字段字典
        :return: 已存在行的 UUID
        """
        where = []
        params = []
        for i, col in enumerate(self.CONFLICT_COLUMNS, 1):
            where.append(f"{col} = ${i}")
            params.append(fields[col])

        sql = f"SELECT id FROM {self.TABLE} WHERE {' AND '.join(where)} LIMIT 1"
        return await conn.fetchval(sql, *params)
