"""pipeline_metadata 表操作"""

import json
import logging
from typing import Optional, List

from .base_repo import BaseRepo

logger = logging.getLogger(__name__)


class PipelineRepo(BaseRepo):
    """流水线元数据表操作"""

    TABLE = "pipeline_metadata"
    CONFLICT_COLUMNS = ("pipeline_id",)

    async def insert_one(self, pipeline_id: str, **fields) -> str:
        """
        插入或忽略一条流水线元数据（主键为 pipeline_id 而非 UUID）
        :return: pipeline_id
        """
        fields["pipeline_id"] = pipeline_id
        columns = list(fields.keys())
        placeholders = [f"${i + 1}" for i in range(len(columns))]
        values = [fields[c] for c in columns]

        sql = (
            f"INSERT INTO {self.TABLE} ({', '.join(columns)}) "
            f"VALUES ({', '.join(placeholders)}) "
            f"ON CONFLICT (pipeline_id) DO NOTHING"
        )
        async with self._pool.acquire() as conn:
            await conn.execute(sql, *values)
        return pipeline_id

    async def get(self, pipeline_id: str) -> Optional[dict]:
        """获取指定流水线的元数据"""
        sql = f"SELECT * FROM {self.TABLE} WHERE pipeline_id = $1"
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(sql, pipeline_id)
            if not row:
                return None
            d = dict(row)
            if isinstance(d.get("files"), str):
                d["files"] = json.loads(d["files"])
            if isinstance(d.get("config"), str):
                d["config"] = json.loads(d["config"])
            return d

    async def update_status(self, pipeline_id: str, status: str):
        """更新流水线状态"""
        sql = (
            f"UPDATE {self.TABLE} SET status = $2, updated_at = NOW() "
            f"WHERE pipeline_id = $1"
        )
        async with self._pool.acquire() as conn:
            await conn.execute(sql, pipeline_id, status)
        logger.info("流水线 %s 状态更新为: %s", pipeline_id, status)

    async def list_all(self, status: Optional[str] = None) -> List[dict]:
        """
        列出流水线元数据，按创建时间倒序。
        :param status: 可选，按状态过滤（如 'completed'）
        :return: 流水线字典列表
        """
        if status:
            sql = f"SELECT * FROM {self.TABLE} WHERE status = $1 ORDER BY created_at DESC"
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(sql, status)
        else:
            sql = f"SELECT * FROM {self.TABLE} ORDER BY created_at DESC"
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(sql)

        result = []
        for row in rows:
            d = dict(row)
            # asyncpg 返回 JSONB 为 str，需要解析为 Python 对象
            if isinstance(d.get("files"), str):
                d["files"] = json.loads(d["files"])
            if isinstance(d.get("config"), str):
                d["config"] = json.loads(d["config"])
            result.append(d)
        return result

    # ================================================================
    # 增量追加：并发锁
    # ================================================================

    async def try_lock(self, pipeline_id: str) -> bool:
        """
        乐观锁：仅当 status='completed' 时将其改为 'appending'。
        利用 UPDATE ... WHERE 的原子性避免并发竞态。
        :return: True 表示抢锁成功
        """
        sql = (
            f"UPDATE {self.TABLE} "
            f"SET status = 'appending', updated_at = NOW() "
            f"WHERE pipeline_id = $1 AND status = 'completed'"
        )
        async with self._pool.acquire() as conn:
            result = await conn.execute(sql, pipeline_id)
            affected = int(result.split()[-1])
        if affected == 1:
            logger.info("流水线 %s 已锁定 (appending)", pipeline_id)
        return affected == 1

    async def release_lock(self, pipeline_id: str, success: bool):
        """
        释放追加锁：
        - 成功：status → 'completed', batch_count += 1
        - 失败：status → 'completed'（恢复可用状态）
        """
        if success:
            sql = (
                f"UPDATE {self.TABLE} "
                f"SET status = 'completed', "
                f"    batch_count = batch_count + 1, "
                f"    updated_at = NOW() "
                f"WHERE pipeline_id = $1"
            )
        else:
            sql = (
                f"UPDATE {self.TABLE} "
                f"SET status = 'completed', updated_at = NOW() "
                f"WHERE pipeline_id = $1"
            )
        async with self._pool.acquire() as conn:
            await conn.execute(sql, pipeline_id)
        logger.info(
            "流水线 %s 锁已释放 (success=%s)", pipeline_id, success
        )

    # ================================================================
    # 增量追加：文件记录（存储在 files JSONB 列）
    # ================================================================

    async def append_file_record(self, pipeline_id: str, file_info: dict):
        """
        向 pipeline_metadata.files JSONB 数组追加一条文件记录。
        file_info 结构: {batch_id, content_hash, source_type, status, created_at}
        """
        sql = (
            f"UPDATE {self.TABLE} "
            f"SET files = files || $2::jsonb, updated_at = NOW() "
            f"WHERE pipeline_id = $1"
        )
        async with self._pool.acquire() as conn:
            await conn.execute(sql, pipeline_id, json.dumps([file_info], ensure_ascii=False))
        logger.info("流水线 %s 追加文件记录: batch=%s", pipeline_id, file_info.get("batch_id"))

    async def update_file_status(
        self, pipeline_id: str, batch_id: str, status: str, error_msg: str = None
    ):
        """
        更新 files JSONB 数组中指定 batch_id 的文件状态。
        使用 jsonb_set 或遍历更新的方式。
        """
        # 读取 → 修改 → 写回（JSONB 数组中定位元素无法直接 UPDATE）
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"SELECT files FROM {self.TABLE} WHERE pipeline_id = $1",
                pipeline_id,
            )
            if not row:
                return
            files = json.loads(row["files"]) if isinstance(row["files"], str) else row["files"]
            for f in files:
                if f.get("batch_id") == batch_id:
                    f["status"] = status
                    if error_msg:
                        f["error_msg"] = error_msg
                    break
            await conn.execute(
                f"UPDATE {self.TABLE} SET files = $2::jsonb, updated_at = NOW() "
                f"WHERE pipeline_id = $1",
                pipeline_id,
                json.dumps(files, ensure_ascii=False),
            )

    async def check_file_exists(self, pipeline_id: str, content_hash: str) -> bool:
        """
        根据 SHA-256 content_hash 检查文件是否已存在于该知识库。
        """
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"SELECT files FROM {self.TABLE} WHERE pipeline_id = $1",
                pipeline_id,
            )
            if not row:
                return False
            files = json.loads(row["files"]) if isinstance(row["files"], str) else row["files"]
            return any(
                f.get("content_hash") == content_hash and f.get("status") != "failed"
                for f in files
            )

    async def get_files(self, pipeline_id: str) -> list:
        """返回 files JSONB 数组，自动补全缺失的 source_name 字段"""
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"SELECT files FROM {self.TABLE} WHERE pipeline_id = $1",
                pipeline_id,
            )
            if not row:
                return []
            files = json.loads(row["files"]) if isinstance(row["files"], str) else row["files"]
            if not files:
                return []
            # 补全旧记录中缺失的 source_name
            for i, f in enumerate(files):
                if not f.get("source_name"):
                    st = f.get("source_type", "")
                    f["source_name"] = "(文本输入)" if st == "text" else f"文件 #{i + 1}"
            return files
