"""PostgreSQL 数据库异步连接控制器（含 pgvector 支持 + Schema 管理 + Repo 属性）

网络稳定性增强：
- 初始连接及重连均带指数退避重试（次数/延迟由 env 控制）
- 连接池通过 _BlockingPool 包装层暴露给各 Repo；
  断线重连期间 _ready 事件处于清除状态，所有 acquire() 调用自动阻塞，
  待重连成功后统一放行，无需修改任何 Repo。
"""

import asyncio
import logging
import os

import asyncpg
from asyncpg.exceptions import PostgresError

from .pipeline_repo import PipelineRepo
from .raw_entity_repo import RawEntityRepo
from .raw_relation_repo import RawRelationRepo
from .raw_triple_repo import RawTripleRepo
from .fused_entity_repo import FusedEntityRepo
from .fused_relation_repo import FusedRelationRepo
from .fused_triple_repo import FusedTripleRepo
from .fused_snapshot_repo import FusedSnapshotRepo
from .schemas import SchemaLoader
from .source_text_repo import SourceTextRepo
from ..user_profile import UserRepo, MemoryRepo
from .conversation_repo import ConversationRepo

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# pgvector 连接初始化回调
# ---------------------------------------------------------------------------

async def _init_pgvector(conn):
    from pgvector.asyncpg import register_vector
    await register_vector(conn)


# ---------------------------------------------------------------------------
# _BlockingPool —— 对 asyncpg.Pool 的轻量包装，断线期间阻塞 acquire()
# ---------------------------------------------------------------------------

class _BlockingAcquireContext:
    """在真正 acquire 之前等待 _ready 事件，实现断线期间的阻塞语义。"""

    __slots__ = ("_pool", "_ready", "_timeout", "_ctx")

    def __init__(self, pool: asyncpg.Pool, ready: asyncio.Event, timeout):
        self._pool = pool
        self._ready = ready
        self._timeout = timeout
        self._ctx = None

    async def __aenter__(self):
        await self._ready.wait()          # 断线时在此阻塞，重连成功后放行
        self._ctx = self._pool.acquire(timeout=self._timeout)
        return await self._ctx.__aenter__()

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return await self._ctx.__aexit__(exc_type, exc_val, exc_tb)


class _BlockingPool:
    """
    将真实的 asyncpg.Pool 包装一层，使 acquire() 受 _ready 门控。
    各 Repo 只需持有本对象，不感知重连逻辑。
    """

    def __init__(self, pool: asyncpg.Pool, ready: asyncio.Event):
        self._inner = pool
        self._ready = ready

    def acquire(self, *, timeout=None):
        return _BlockingAcquireContext(self._inner, self._ready, timeout)

    @property
    def _closed(self) -> bool:
        return self._inner._closed

    async def close(self):
        await self._inner.close()

    # 透传其余 Pool 属性/方法（execute 等直接调用场景）
    def __getattr__(self, item):
        return getattr(self._inner, item)


# ---------------------------------------------------------------------------
# PostgresController
# ---------------------------------------------------------------------------

class PostgresController:
    """PostgreSQL 数据库异步连接控制器"""

    def __init__(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
        database: str,
        *,
        connect_timeout: float = 30.0,
        command_timeout: float = 120.0,
        max_retries: int = 7,
        retry_base_delay: float = 2.0,
    ):
        """
        :param host:              数据库主机
        :param port:              数据库端口
        :param user:              用户名
        :param password:          密码
        :param database:          数据库名
        :param connect_timeout:   单次连接尝试超时（秒）
        :param command_timeout:   单条 SQL 命令执行超时（秒）
        :param max_retries:       断线后最大重拨次数
        :param retry_base_delay:  指数退避基础延迟（秒），实际延迟 = base * 2^attempt
        """
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._database = database

        self._connect_timeout = connect_timeout
        self._command_timeout = command_timeout
        self._max_retries = max_retries
        self._retry_base_delay = retry_base_delay

        self._raw_pool: asyncpg.Pool | None = None
        self._blocking_pool: _BlockingPool | None = None

        # _ready: 已连接时 set，断线/重连时 clear；控制 acquire() 阻塞
        self._ready = asyncio.Event()
        # _reconnect_lock: 保证同一时刻只有一个重连任务
        self._reconnect_lock = asyncio.Lock()

        self._schema_loader = SchemaLoader()

        # Repo 实例（连接后初始化）
        self._pipelines: PipelineRepo | None = None
        self._source_texts: SourceTextRepo | None = None
        self._raw_triples: RawTripleRepo | None = None
        self._raw_entities: RawEntityRepo | None = None
        self._raw_relations: RawRelationRepo | None = None
        self._fused_entities: FusedEntityRepo | None = None
        self._fused_relations: FusedRelationRepo | None = None
        self._fused_triples: FusedTripleRepo | None = None
        self._fused_snapshots: FusedSnapshotRepo | None = None
        self._users: UserRepo | None = None
        self._memories: MemoryRepo | None = None
        self._conversations: ConversationRepo | None = None

    # ------------------------------------------------------------------
    # 内部连接逻辑
    # ------------------------------------------------------------------

    async def _try_build_pool(self) -> asyncpg.Pool:
        """创建 asyncpg 连接池（不含重试）。失败则抛出异常。"""
        # 先用单连接确保扩展存在
        conn = await asyncio.wait_for(
            asyncpg.connect(
                host=self._host, port=self._port,
                user=self._user, password=self._password,
                database=self._database,
            ),
            timeout=self._connect_timeout,
        )
        try:
            await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await conn.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"')
        finally:
            await conn.close()

        pool = await asyncio.wait_for(
            asyncpg.create_pool(
                host=self._host,
                port=self._port,
                user=self._user,
                password=self._password,
                database=self._database,
                init=_init_pgvector,
                command_timeout=self._command_timeout,
            ),
            timeout=self._connect_timeout,
        )
        return pool

    async def _connect_with_retry(self, label: str = "连接"):
        """
        带指数退避重试的连接流程。
        :param label: 日志中使用的操作名称（"连接" / "重连"）
        """
        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                pool = await self._try_build_pool()
                self._raw_pool = pool
                self._blocking_pool = _BlockingPool(pool, self._ready)
                self._init_repos()
                self._ready.set()
                logger.info(
                    "PostgreSQL %s成功（host=%s, db=%s，第 %d 次尝试）",
                    label, self._host, self._database, attempt + 1,
                )
                return
            except (PostgresError, OSError, asyncio.TimeoutError, Exception) as exc:
                last_exc = exc
                if attempt >= self._max_retries:
                    break
                delay = self._retry_base_delay * (2 ** attempt)
                logger.warning(
                    "PostgreSQL %s失败（第 %d/%d 次）: %s — %.1f 秒后重试",
                    label, attempt + 1, self._max_retries, exc, delay,
                )
                await asyncio.sleep(delay)

        logger.error(
            "PostgreSQL %s彻底失败（已重试 %d 次）: %s",
            label, self._max_retries, last_exc, exc_info=True,
        )
        self._raw_pool = None
        self._blocking_pool = None
        raise last_exc

    async def _connect_async(self):
        """初始连接入口，供 __await__ / __aenter__ 调用。"""
        await self._connect_with_retry(label="连接")
        return self

    def _init_repos(self):
        """用最新的 _blocking_pool 重建所有 Repo 实例。"""
        p = self._blocking_pool
        self._pipelines = PipelineRepo(p)
        self._source_texts = SourceTextRepo(p)
        self._raw_triples = RawTripleRepo(p)
        self._raw_entities = RawEntityRepo(p)
        self._raw_relations = RawRelationRepo(p)
        self._fused_entities = FusedEntityRepo(p)
        self._fused_relations = FusedRelationRepo(p)
        self._fused_triples = FusedTripleRepo(p)
        self._fused_snapshots = FusedSnapshotRepo(p)
        self._users = UserRepo(p)
        self._memories = MemoryRepo(p)
        self._conversations = ConversationRepo(p)

    # ------------------------------------------------------------------
    # 重连公共接口
    # ------------------------------------------------------------------

    async def reconnect(self):
        """
        主动触发重连。断线期间所有 acquire() 调用将在 _ready.wait() 阻塞，
        重连成功后统一放行。同一时刻只允许一个重连任务执行。
        """
        async with self._reconnect_lock:
            if self.is_connected:
                return  # 已有其他协程抢先完成了重连
            self._ready.clear()  # 关闭门控，阻塞新的 acquire()
            # 关闭旧连接池（忽略关闭错误）
            if self._raw_pool is not None:
                try:
                    await self._raw_pool.close()
                except Exception:
                    pass
                self._raw_pool = None
                self._blocking_pool = None
            await self._connect_with_retry(label="重连")

    # ------------------------------------------------------------------
    # 公共接口
    # ------------------------------------------------------------------

    def __await__(self):
        return self._connect_async().__await__()

    @property
    def is_connected(self) -> bool:
        return self._raw_pool is not None and not self._raw_pool._closed

    # ---- Repo 属性 ----

    @property
    def pipelines(self) -> PipelineRepo:
        return self._pipelines

    @property
    def source_texts(self) -> SourceTextRepo:
        return self._source_texts

    @property
    def raw_triples(self) -> RawTripleRepo:
        return self._raw_triples

    @property
    def raw_entities(self) -> RawEntityRepo:
        return self._raw_entities

    @property
    def raw_relations(self) -> RawRelationRepo:
        return self._raw_relations

    @property
    def fused_entities(self) -> FusedEntityRepo:
        return self._fused_entities

    @property
    def fused_relations(self) -> FusedRelationRepo:
        return self._fused_relations

    @property
    def fused_triples(self) -> FusedTripleRepo:
        return self._fused_triples

    @property
    def fused_snapshots(self) -> FusedSnapshotRepo:
        return self._fused_snapshots

    @property
    def users(self) -> UserRepo:
        return self._users

    @property
    def memories(self) -> MemoryRepo:
        return self._memories

    @property
    def conversations(self) -> ConversationRepo:
        return self._conversations

    # ---- Schema 管理 ----

    async def setup_schema(self):
        """按顺序执行全部 SQL DDL 创建表结构"""
        sqls = self._schema_loader.load_all_ordered()
        async with self._blocking_pool.acquire() as conn:
            await self._migrate_vector_dimensions(conn)
            await conn.execute(
                "ALTER TABLE pipeline_metadata ADD COLUMN IF NOT EXISTS alias TEXT"
            )
            for sql in sqls:
                await conn.execute(sql)

            # ----------------------------------------------------------
            # 增量追加功能所需的列迁移
            # ----------------------------------------------------------
            # pipeline_metadata 新列
            await conn.execute(
                "ALTER TABLE pipeline_metadata "
                "ADD COLUMN IF NOT EXISTS batch_count INT NOT NULL DEFAULT 0"
            )
            await conn.execute(
                "ALTER TABLE pipeline_metadata "
                "ADD COLUMN IF NOT EXISTS files JSONB NOT NULL DEFAULT '[]'"
            )

            # 中间表添加 batch_id 列
            for table in (
                "source_texts", "raw_triples", "raw_entities",
                "raw_relations", "fused_triples",
            ):
                await conn.execute(
                    f"ALTER TABLE {table} "
                    f"ADD COLUMN IF NOT EXISTS batch_id TEXT"
                )
                await conn.execute(
                    f"CREATE INDEX IF NOT EXISTS idx_{table}_batch "
                    f"ON {table} (batch_id)"
                )

            # source_texts 添加 content_hash 列
            await conn.execute(
                "ALTER TABLE source_texts "
                "ADD COLUMN IF NOT EXISTS content_hash TEXT"
            )

        logger.info("数据库 Schema 初始化完成（%d 个 SQL 文件）", len(sqls))

    async def _migrate_vector_dimensions(self, conn, target_dim: int = 2000):
        """检测并修复 vector 列的维度不匹配"""
        tables_cols = [
            ("raw_entities", "vector"),
            ("raw_relations", "vector"),
            ("fused_entities", "vector"),
            ("fused_relations", "vector"),
        ]
        for table, col in tables_cols:
            row = await conn.fetchrow(
                """
                SELECT format_type(a.atttypid, a.atttypmod) AS col_type
                FROM pg_attribute a
                JOIN pg_class c ON a.attrelid = c.oid
                JOIN pg_namespace n ON c.relnamespace = n.oid
                WHERE c.relname = $1 AND a.attname = $2 AND a.attnum > 0
                  AND n.nspname = current_schema()
                """,
                table, col,
            )
            if row is None:
                continue
            expected = f"vector({target_dim})"
            if row["col_type"] == expected:
                continue
            logger.warning(
                "向量维度不匹配：%s.%s 当前为 %s，迁移至 %s（已有向量将置 NULL）",
                table, col, row["col_type"], expected,
            )
            indexes = await conn.fetch(
                "SELECT indexname FROM pg_indexes WHERE tablename = $1 AND indexdef LIKE '%' || $2 || '%'",
                table, col,
            )
            for idx in indexes:
                await conn.execute(f'DROP INDEX IF EXISTS {idx["indexname"]}')
            await conn.execute(
                f"ALTER TABLE {table} ALTER COLUMN {col} TYPE vector({target_dim}) USING NULL"
            )
            logger.info("已将 %s.%s 迁移至 vector(%d)", table, col, target_dim)

    async def clear_fused_data(self, pipeline_id: str):
        """按 FK 依赖顺序删除融合数据（用于全量重建融合）"""
        await self._fused_triples.delete_by_pipeline(pipeline_id)
        await self._fused_entities.delete_by_pipeline(pipeline_id)
        await self._fused_relations.delete_by_pipeline(pipeline_id)
        logger.info("已清除流水线 %s 的全部融合数据", pipeline_id)

    # ---- 生命周期 ----

    async def close(self):
        """关闭连接池"""
        self._ready.clear()
        if self._raw_pool is not None:
            await self._raw_pool.close()
            self._raw_pool = None
            self._blocking_pool = None
            logger.info("PostgreSQL 连接池已关闭")

    async def __aenter__(self):
        await self._connect_async()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()


# ---------------------------------------------------------------------------
# 工厂函数：从环境变量构造控制器
# ---------------------------------------------------------------------------

def create_controller_from_env() -> "PostgresController":
    """从环境变量读取所有参数（含网络稳定性配置）并构造控制器。"""
    return PostgresController(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ["POSTGRES_PORT"]),
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        database=os.environ["POSTGRES_DATABASE"],
        connect_timeout=float(os.getenv("POSTGRES_CONNECT_TIMEOUT", "30")),
        command_timeout=float(os.getenv("POSTGRES_COMMAND_TIMEOUT", "120")),
        max_retries=int(os.getenv("POSTGRES_MAX_RETRIES", "7")),
        retry_base_delay=float(os.getenv("POSTGRES_RETRY_BASE_DELAY", "2.0")),
    )
