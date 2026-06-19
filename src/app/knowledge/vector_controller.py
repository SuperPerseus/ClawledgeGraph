"""向量化模型调用控制器"""

import logging
from typing import List, Optional

from langchain_openai import OpenAIEmbeddings

from ..utils import AsyncJobScheduler, FailedRequest

logger = logging.getLogger(__name__)


class VectorController:
    """
    向量化控制器：基于 LangChain OpenAIEmbeddings 的异步封装。
    内置优先级任务调度器，支持并发批量 embedding 请求、超时控制与指数退避重试。
    """

    def __init__(
        self,
        api_key: str,
        base_url: Optional[str] = None,
        model: str = "text-embedding-ada-002",
        dimensions: Optional[int] = None,
        max_concurrency: int = 50,
        max_retries: int = 3,
        timeout: float = 600.0
    ):
        """
        :param api_key: OpenAI API 密钥
        :param base_url: 自定义API地址
        :param model: 嵌入模型名称
        :param dimensions: 向量维度（仅 text-embedding-3-* 支持，None 表示使用模型默认值）
        :param max_concurrency: 最大并发原子请求数（worker 数量）
        :param max_retries: 单个原子请求的最大重试次数
        :param timeout: 单次原子调用的超时秒数
        """
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._dimensions = dimensions
        self._embeddings: Optional[OpenAIEmbeddings] = None
        self._scheduler = AsyncJobScheduler(max_concurrency, max_retries, timeout)

    @property
    def model(self) -> str:
        """获取当前使用的嵌入模型名称"""
        return self._model

    async def connect(self):
        """初始化 OpenAIEmbeddings 实例并启动调度器"""
        if self._embeddings is not None:
            return

        try:
            kwargs = {"api_key": self._api_key, "model": self._model}
            if self._base_url:
                kwargs["openai_api_base"] = self._base_url
            if self._dimensions is not None:
                kwargs["dimensions"] = self._dimensions
            self._embeddings = OpenAIEmbeddings(**kwargs)
            await self._scheduler.start()
            logger.info("向量化控制器连接成功 (模型: %s)", self._model)
        except Exception as e:
            logger.error("向量化控制器连接失败: %s", str(e), exc_info=True)
            raise

    async def close(self):
        """停止调度器并重置控制器状态"""
        await self._scheduler.stop()
        self._embeddings = None
        logger.info("向量化控制器已关闭")

    async def embed(self, text: str) -> List[float]:
        """
        将单个文本转换为向量
        :param text: 输入文本
        :return: 向量表示
        """
        if self._embeddings is None:
            await self.connect()

        try:
            vector = await self._embeddings.aembed_query(text)
            logger.debug("文本向量化成功: %s (长度: %d)", text[:30], len(vector))
            return vector
        except Exception as e:
            logger.error("文本向量化失败: %s", str(e), exc_info=True)
            raise

    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        批量将文本转换为向量
        :param texts: 输入文本列表
        :return: 向量列表
        """
        if self._embeddings is None:
            await self.connect()

        try:
            vectors = await self._embeddings.aembed_documents(texts)
            logger.debug("批量向量化成功: %d 个文本", len(texts))
            return vectors
        except Exception as e:
            logger.error("批量向量化失败: %s", str(e), exc_info=True)
            raise

    async def schedule_batch(
        self,
        task_fns: list,
        priority: Optional[int] = None,
        timeout: Optional[float] = None,
    ) -> list:
        """
        提交一批原子向量化任务到调度器并发执行。
        :param task_fns: 可重复调用的异步工厂函数列表
        :param priority: 优先级（越小越优先），默认 len(task_fns)
        :param timeout: 单次原子调用超时秒数，None 时使用控制器全局默认值
        :return: 与 task_fns 等长的结果列表，失败位置为 FailedRequest
        """
        if self._embeddings is None:
            await self.connect()
        return await self._scheduler.submit(task_fns, priority, timeout)

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
