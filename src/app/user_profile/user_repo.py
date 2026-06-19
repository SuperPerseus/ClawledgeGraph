"""用户表数据访问层"""

import logging
from typing import Callable, List, Optional
from uuid import UUID

import asyncpg

logger = logging.getLogger(__name__)


class UserRepo:
    """用户表数据访问"""

    TABLE = "users"

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def get_by_id(self, user_id: UUID) -> Optional[asyncpg.Record]:
        """根据ID查询用户"""
        sql = f"SELECT * FROM {self.TABLE} WHERE id = $1 AND is_active = TRUE"
        async with self._pool.acquire() as conn:
            return await conn.fetchrow(sql, user_id)

    async def list_users(self) -> List[asyncpg.Record]:
        """列出全部用户（包括停用状态，按创建时间倒序）"""
        sql = (
            f"SELECT id, username, neo4j_label, created_at, is_active "
            f"FROM {self.TABLE} ORDER BY created_at DESC"
        )
        async with self._pool.acquire() as conn:
            return await conn.fetch(sql)

    async def delete_by_id(self, user_id: UUID) -> bool:
        """
        硬删除用户。
        依赖外键 ON DELETE CASCADE：会连带删除 user_memories、memory_operations、
        conversations、conversation_messages 等关联数据。
        """
        sql = f"DELETE FROM {self.TABLE} WHERE id = $1"
        async with self._pool.acquire() as conn:
            result = await conn.execute(sql, user_id)
            count = int(result.split()[-1])
            if count > 0:
                logger.info("删除用户成功: id=%s", user_id)
            return count > 0

    async def get_by_username(self, username: str) -> Optional[asyncpg.Record]:
        """根据用户名查询用户"""
        sql = f"SELECT * FROM {self.TABLE} WHERE username = $1 AND is_active = TRUE"
        async with self._pool.acquire() as conn:
            return await conn.fetchrow(sql, username)

    async def create_user(
        self,
        username: str,
        password_hash: str,
        neo4j_label: str = "",
        label_factory: Optional[Callable[[UUID], str]] = None,
    ) -> UUID:
        """
        创建新用户。

        若提供 label_factory，则在事务内用真实 user_id 生成 neo4j_label 并更新，
        避免注册时用临时/随机 ID 作标签导致标签与用户 ID 脱钩的问题。

        :param username:       用户名
        :param password_hash:  已哈希的密码
        :param neo4j_label:    直接指定标签（与 label_factory 二选一）
        :param label_factory:  接受 UUID 返回标签字符串的工厂函数（优先级更高）
        :return: 新用户 ID
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                # 第一步：INSERT 获取数据库分配的真实 user_id
                # neo4j_label 暂时用 UUID 字符串占位，满足 NOT NULL + UNIQUE 约束
                user_id: UUID = await conn.fetchval(
                    f"""
                    INSERT INTO {self.TABLE} (username, password_hash, neo4j_label)
                    VALUES ($1, $2, uuid_generate_v4()::text)
                    RETURNING id
                    """,
                    username, password_hash,
                )

                # 第二步：确定最终标签并更新
                final_label = label_factory(user_id) if label_factory else neo4j_label
                await conn.execute(
                    f"UPDATE {self.TABLE} SET neo4j_label = $1 WHERE id = $2",
                    final_label, user_id,
                )

                logger.info(
                    "创建用户成功: %s, id=%s, neo4j_label=%s",
                    username, user_id, final_label,
                )
                return user_id

    async def username_exists(self, username: str) -> bool:
        """检查用户名是否已存在"""
        sql = f"SELECT 1 FROM {self.TABLE} WHERE username = $1"
        async with self._pool.acquire() as conn:
            return await conn.fetchval(sql, username) is not None
