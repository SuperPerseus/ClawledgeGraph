import logging
from neo4j import AsyncGraphDatabase, AsyncDriver
from neo4j.exceptions import Neo4jError

logger = logging.getLogger(__name__)


class Neo4jController:
    """Neo4j 数据库异步连接控制器"""

    def __init__(self, host: str, port: int, user: str, password: str, database: str = "neo4j"):
        """
        :param host: 数据库主机地址
        :param port: Bolt 协议端口（默认 7687）
        :param user: 用户名
        :param password: 密码
        :param database: 数据库名称（默认 neo4j）
        """
        self._uri = f"bolt://{host}:{port}"
        self._user = user
        self._password = password
        self._database = database
        self._driver: AsyncDriver | None = None

    async def _connect_async(self):
        """建立驱动连接并验证可达性"""
        try:
            self._driver = AsyncGraphDatabase.driver(
                self._uri,
                auth=(self._user, self._password),
            )
            await self._driver.verify_connectivity()
            logger.info("成功连接到 Neo4j 数据库 (uri: %s, database: %s)", self._uri, self._database)
            return self
        except Neo4jError as e:
            logger.error("Neo4j 连接失败: %s", str(e), exc_info=True)
            self._driver = None
            raise

    def __await__(self):
        """支持直接 await 实例来建立连接"""
        return self._connect_async().__await__()

    @property
    def is_connected(self) -> bool:
        """返回驱动是否可用"""
        return self._driver is not None

    def session(self):
        """返回一个异步 Session，用于执行 Cypher 查询"""
        if self._driver is None:
            raise RuntimeError("Neo4j 驱动未连接，请先 await 实例或使用 async with")
        return self._driver.session(database=self._database)

    async def close(self):
        """关闭驱动连接"""
        if self._driver is not None:
            await self._driver.close()
            self._driver = None
            logger.info("Neo4j 驱动连接已关闭")

    async def __aenter__(self):
        await self._connect_async()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
