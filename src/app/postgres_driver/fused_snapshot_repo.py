"""fused_snapshots 表操作：增量追加前备份 fused_entities / fused_relations，失败时恢复"""

import json
import logging
from datetime import datetime, timezone
from typing import List

from .base_repo import BaseRepo

logger = logging.getLogger(__name__)


class FusedSnapshotRepo(BaseRepo):
    """融合数据快照操作：用于增量追加的原子回滚"""

    TABLE = "fused_snapshots"
    CONFLICT_COLUMNS = ("id",)

    # ------------------------------------------------------------------
    # 快照创建
    # ------------------------------------------------------------------

    async def create_snapshot(self, pipeline_id: str, batch_id: str) -> int:
        """
        将指定 pipeline 的 fused_entities 和 fused_relations 全部行序列化写入快照表。
        vector 列不保存（体积大且可重建），恢复时 vector 设 NULL。
        使用事务 + executemany 批量写入，避免逐行 INSERT 导致长连接超时。
        :return: 写入的快照行数
        """
        count = 0
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                # ---- 快照 fused_entities（不含 vector 列）----
                rows = await conn.fetch(
                    "SELECT id, name, entity_type, aliases, original_entities, "
                    "properties, pipeline_id, created_at "
                    "FROM fused_entities WHERE pipeline_id = $1",
                    pipeline_id,
                )
                if rows:
                    batch_args = []
                    for row in rows:
                        data = {
                            "name": row["name"],
                            "entity_type": row["entity_type"],
                            "aliases": list(row["aliases"]),
                            "original_entities": list(row["original_entities"]),
                            "properties": json.loads(row["properties"])
                            if isinstance(row["properties"], str)
                            else dict(row["properties"]),
                            "pipeline_id": row["pipeline_id"],
                            "created_at": row["created_at"].isoformat(),
                        }
                        batch_args.append((
                            pipeline_id,
                            batch_id,
                            "fused_entities",
                            json.dumps(data, ensure_ascii=False),
                            row["id"],
                        ))
                    await conn.executemany(
                        "INSERT INTO fused_snapshots "
                        "(pipeline_id, batch_id, table_name, row_data, row_id) "
                        "VALUES ($1, $2, $3, $4, $5)",
                        batch_args,
                    )
                    count += len(batch_args)

                # ---- 快照 fused_relations（不含 vector 列）----
                rows = await conn.fetch(
                    "SELECT id, name, aliases, original_relations, "
                    "pipeline_id, created_at "
                    "FROM fused_relations WHERE pipeline_id = $1",
                    pipeline_id,
                )
                if rows:
                    batch_args = []
                    for row in rows:
                        data = {
                            "name": row["name"],
                            "aliases": list(row["aliases"]),
                            "original_relations": list(row["original_relations"]),
                            "pipeline_id": row["pipeline_id"],
                            "created_at": row["created_at"].isoformat(),
                        }
                        batch_args.append((
                            pipeline_id,
                            batch_id,
                            "fused_relations",
                            json.dumps(data, ensure_ascii=False),
                            row["id"],
                        ))
                    await conn.executemany(
                        "INSERT INTO fused_snapshots "
                        "(pipeline_id, batch_id, table_name, row_data, row_id) "
                        "VALUES ($1, $2, $3, $4, $5)",
                        batch_args,
                    )
                    count += len(batch_args)

        logger.info(
            "快照创建完成: pipeline=%s batch=%s 共 %d 行", pipeline_id, batch_id, count
        )
        return count

    # ------------------------------------------------------------------
    # 快照恢复
    # ------------------------------------------------------------------

    async def restore_snapshot(self, pipeline_id: str, batch_id: str) -> int:
        """
        从快照恢复 fused_entities 和 fused_relations：
        1. 删除当前 pipeline 的 fused_entities + fused_relations
        2. 从快照插入恢复（vector 设 NULL，后续可重建）
        created_at 从 ISO 字符串解析为 datetime 对象后传入 asyncpg。
        :return: 恢复的行数
        """
        count = 0
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                # 先删除 fused_triples 的 FK 引用（当前 pipeline 的全部）
                await conn.execute(
                    "DELETE FROM fused_triples WHERE pipeline_id = $1", pipeline_id
                )

                # 删除当前 fused_entities + fused_relations
                await conn.execute(
                    "DELETE FROM fused_entities WHERE pipeline_id = $1", pipeline_id
                )
                await conn.execute(
                    "DELETE FROM fused_relations WHERE pipeline_id = $1", pipeline_id
                )

                # 恢复 fused_entities
                entity_rows = await conn.fetch(
                    "SELECT row_id, row_data FROM fused_snapshots "
                    "WHERE batch_id = $1 AND table_name = 'fused_entities'",
                    batch_id,
                )
                if entity_rows:
                    batch_args = []
                    for row in entity_rows:
                        data = json.loads(row["row_data"])
                        created_at = datetime.fromisoformat(data["created_at"])
                        batch_args.append((
                            row["row_id"],
                            data["name"],
                            data["entity_type"],
                            data.get("aliases", []),
                            data.get("original_entities", []),
                            json.dumps(data.get("properties", {})),
                            data["pipeline_id"],
                            created_at,
                        ))
                    await conn.executemany(
                        "INSERT INTO fused_entities "
                        "(id, name, entity_type, vector, aliases, original_entities, "
                        "properties, pipeline_id, created_at) "
                        "VALUES ($1, $2, $3, NULL, $4, $5, $6, $7, $8)",
                        batch_args,
                    )
                    count += len(batch_args)

                # 恢复 fused_relations
                relation_rows = await conn.fetch(
                    "SELECT row_id, row_data FROM fused_snapshots "
                    "WHERE batch_id = $1 AND table_name = 'fused_relations'",
                    batch_id,
                )
                if relation_rows:
                    batch_args = []
                    for row in relation_rows:
                        data = json.loads(row["row_data"])
                        created_at = datetime.fromisoformat(data["created_at"])
                        batch_args.append((
                            row["row_id"],
                            data["name"],
                            data.get("aliases", []),
                            data.get("original_relations", []),
                            data["pipeline_id"],
                            created_at,
                        ))
                    await conn.executemany(
                        "INSERT INTO fused_relations "
                        "(id, name, vector, aliases, original_relations, "
                        "pipeline_id, created_at) "
                        "VALUES ($1, $2, NULL, $3, $4, $5, $6)",
                        batch_args,
                    )
                    count += len(batch_args)

        logger.info(
            "快照恢复完成: pipeline=%s batch=%s 共恢复 %d 行",
            pipeline_id, batch_id, count,
        )
        return count

    # ------------------------------------------------------------------
    # 快照清理
    # ------------------------------------------------------------------

    async def delete_snapshot(self, batch_id: str) -> int:
        """删除指定 batch_id 的全部快照行"""
        sql = f"DELETE FROM {self.TABLE} WHERE batch_id = $1"
        async with self._pool.acquire() as conn:
            result = await conn.execute(sql, batch_id)
            deleted = int(result.split()[-1])
        logger.info("快照已清理: batch=%s 删除 %d 行", batch_id, deleted)
        return deleted
