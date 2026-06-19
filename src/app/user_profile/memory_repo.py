"""用户记忆表数据访问层"""

import logging
from contextlib import asynccontextmanager
from typing import List, Optional
from uuid import UUID

import asyncpg

logger = logging.getLogger(__name__)


class MemoryRepo:
    """用户记忆表数据访问"""

    TABLE = "user_memories"

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def get_all_by_user(self, user_id: UUID) -> List[asyncpg.Record]:
        """获取用户的全部记忆"""
        sql = f"""
            SELECT * FROM {self.TABLE}
            WHERE user_id = $1
            ORDER BY id
        """
        async with self._pool.acquire() as conn:
            return await conn.fetch(sql, user_id)

    async def get_by_id(self, memory_id: UUID, user_id: UUID) -> Optional[asyncpg.Record]:
        """获取指定 ID 的记忆（同时校验归属）"""
        sql = f"SELECT * FROM {self.TABLE} WHERE id = $1 AND user_id = $2"
        async with self._pool.acquire() as conn:
            return await conn.fetchrow(sql, memory_id, user_id)

    async def delete_by_id(self, memory_id: UUID, user_id: UUID) -> bool:
        """删除指定 ID 的记忆（同时校验归属），返回是否成功删除"""
        sql = f"DELETE FROM {self.TABLE} WHERE id = $1 AND user_id = $2"
        async with self._pool.acquire() as conn:
            result = await conn.execute(sql, memory_id, user_id)
            count = int(result.split()[-1])
            if count > 0:
                logger.info("删除记忆 %s（用户 %s）", memory_id, user_id)
            return count > 0

    async def delete_all_by_user(
        self,
        user_id: UUID,
        conn: Optional[asyncpg.Connection] = None
    ) -> int:
        """删除用户的全部记忆（全表删除）"""
        sql = f"DELETE FROM {self.TABLE} WHERE user_id = $1"

        if conn is not None:
            # 在事务中执行
            result = await conn.execute(sql, user_id)
            count = int(result.split()[-1])
            logger.info("删除用户 %s 的 %d 条记忆", user_id, count)
            return count
        else:
            # 独立执行
            async with self._pool.acquire() as conn:
                result = await conn.execute(sql, user_id)
                count = int(result.split()[-1])
                logger.info("删除用户 %s 的 %d 条记忆", user_id, count)
                return count

    async def insert_batch(
        self,
        user_id: UUID,
        triples: List[dict],
        conn: Optional[asyncpg.Connection] = None
    ) -> List[UUID]:
        """
        批量插入新记忆
        :param triples: 三元组字典列表
        :return: 插入的记忆ID列表
        """
        if not triples:
            return []

        sql = f"""
            INSERT INTO {self.TABLE}
            (user_id, head, head_type, relation, tail, tail_type, confidence)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            RETURNING id
        """

        ids = []

        if conn is not None:
            # 在事务中执行
            for triple in triples:
                row_id = await conn.fetchval(
                    sql,
                    user_id,
                    triple["head"],
                    triple.get("head_type", "Unknown"),
                    triple["relation"],
                    triple["tail"],
                    triple.get("tail_type", "Unknown"),
                    triple.get("confidence", 1.0)
                )
                ids.append(row_id)
        else:
            # 独立执行
            async with self._pool.acquire() as conn:
                for triple in triples:
                    row_id = await conn.fetchval(
                        sql,
                        user_id,
                        triple["head"],
                        triple.get("head_type", "Unknown"),
                        triple["relation"],
                        triple["tail"],
                        triple.get("tail_type", "Unknown"),
                        triple.get("confidence", 1.0)
                    )
                    ids.append(row_id)

        logger.info("为用户 %s 插入 %d 条记忆", user_id, len(triples))
        return ids

    @asynccontextmanager
    async def transaction(self):
        """提供事务上下文管理器"""
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                yield conn

    async def log_operation(
        self,
        user_id: UUID,
        forgotten: int,
        updated: int,
        added: int,
        final_count: int
    ) -> None:
        """记录记忆操作日志"""
        sql = """
            INSERT INTO memory_operations
            (user_id, forgotten_count, updated_count, added_count, final_count)
            VALUES ($1, $2, $3, $4, $5)
        """
        async with self._pool.acquire() as conn:
            await conn.execute(sql, user_id, forgotten, updated, added, final_count)
            logger.info(
                "记录记忆操作: 用户=%s, 遗忘=%d, 更新=%d, 新增=%d, 最终=%d",
                user_id, forgotten, updated, added, final_count
            )
