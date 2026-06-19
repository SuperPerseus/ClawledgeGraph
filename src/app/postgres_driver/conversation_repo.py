"""用户对话历史数据访问层"""

import logging
from typing import List, Optional
from uuid import UUID

import asyncpg

logger = logging.getLogger(__name__)


class ConversationRepo:
    """对话会话 + 消息的 CRUD 数据访问层

    数据模型：
    - conversations: 对话元数据（id, user_id, pipeline_id, title, created_at）
    - conversation_messages: 消息行（conversation_id, position, role, content）

    position 从 0 开始，代表消息在对话中的顺序；更新时全量替换消息列表。
    """

    CONV_TABLE = "conversations"
    MSG_TABLE  = "conversation_messages"

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    # ------------------------------------------------------------------
    # 对话级别操作
    # ------------------------------------------------------------------

    async def list_by_user(self, user_id: UUID) -> List[asyncpg.Record]:
        """返回用户的全部对话元数据，按 created_at 降序"""
        sql = f"""
            SELECT id, user_id, pipeline_id, title, created_at
            FROM {self.CONV_TABLE}
            WHERE user_id = $1
            ORDER BY created_at DESC
        """
        async with self._pool.acquire() as conn:
            return await conn.fetch(sql, user_id)

    async def get_with_messages(self, conv_id: UUID, user_id: UUID) -> Optional[dict]:
        """
        按 id + user_id 获取对话及其消息列表（鉴权校验 user_id）。
        返回 None 表示不存在或无权访问。
        """
        async with self._pool.acquire() as conn:
            conv = await conn.fetchrow(
                f"SELECT * FROM {self.CONV_TABLE} WHERE id = $1 AND user_id = $2",
                conv_id, user_id,
            )
            if conv is None:
                return None

            msgs = await conn.fetch(
                f"""
                SELECT role, content FROM {self.MSG_TABLE}
                WHERE conversation_id = $1
                ORDER BY position
                """,
                conv_id,
            )

        return {
            "id":          str(conv["id"]),
            "user_id":     str(conv["user_id"]),
            "pipeline_id": conv["pipeline_id"],
            "title":       conv["title"],
            "created_at":  conv["created_at"],
            "messages":    [{"role": m["role"], "content": m["content"]} for m in msgs],
        }

    async def create(
        self,
        user_id: UUID,
        conv_id: UUID,
        pipeline_id: str,
        title: str,
        created_at: int,
        messages: List[dict],
    ) -> dict:
        """
        创建新对话，同时批量写入初始消息。
        :param conv_id:    前端生成的 UUID，作为全局唯一 ID
        :param created_at: 毫秒时间戳（前端 Date.now()）
        :param messages:   [{"role": ..., "content": ...}, ...]
        :return: 完整对话 dict
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    f"""
                    INSERT INTO {self.CONV_TABLE}
                    (id, user_id, pipeline_id, title, created_at)
                    VALUES ($1, $2, $3, $4, $5)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    conv_id, user_id, pipeline_id, title, created_at,
                )
                await self._replace_messages(conn, conv_id, messages)

        return {
            "id":          str(conv_id),
            "user_id":     str(user_id),
            "pipeline_id": pipeline_id,
            "title":       title,
            "created_at":  created_at,
            "messages":    messages,
        }

    async def update(
        self,
        conv_id: UUID,
        user_id: UUID,
        title: Optional[str],
        messages: Optional[List[dict]],
    ) -> bool:
        """
        更新对话标题和/或消息列表。
        消息列表采用全量替换策略（删除 + 批量插入）。
        :return: True 表示成功，False 表示对话不存在或无权限
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                # 验证归属权
                exists = await conn.fetchval(
                    f"SELECT 1 FROM {self.CONV_TABLE} WHERE id = $1 AND user_id = $2",
                    conv_id, user_id,
                )
                if not exists:
                    return False

                if title is not None:
                    await conn.execute(
                        f"UPDATE {self.CONV_TABLE} SET title = $1 WHERE id = $2",
                        title, conv_id,
                    )

                if messages is not None:
                    await self._replace_messages(conn, conv_id, messages)

        return True

    async def delete(self, conv_id: UUID, user_id: UUID) -> bool:
        """
        删除对话（消息通过 ON DELETE CASCADE 自动清理）。
        :return: True 表示成功
        """
        async with self._pool.acquire() as conn:
            result = await conn.execute(
                f"DELETE FROM {self.CONV_TABLE} WHERE id = $1 AND user_id = $2",
                conv_id, user_id,
            )
        count = int(result.split()[-1])
        if count:
            logger.info("删除对话 %s（用户 %s）", conv_id, user_id)
        return count > 0

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    async def _replace_messages(
        self,
        conn: asyncpg.Connection,
        conv_id: UUID,
        messages: List[dict],
    ) -> None:
        """在事务连接内全量替换消息（删旧 + 批量插新）"""
        await conn.execute(
            f"DELETE FROM {self.MSG_TABLE} WHERE conversation_id = $1",
            conv_id,
        )
        if messages:
            await conn.executemany(
                f"""
                INSERT INTO {self.MSG_TABLE}
                (conversation_id, position, role, content)
                VALUES ($1, $2, $3, $4)
                """,
                [
                    (conv_id, i, m["role"], m["content"])
                    for i, m in enumerate(messages)
                ],
            )
