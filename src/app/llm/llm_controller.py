import logging
from typing import AsyncIterator, List, Dict, Optional

import httpx
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from openai import AuthenticationError, APIError

from ..utils import AsyncJobScheduler, FailedRequest

logger = logging.getLogger(__name__)

_ROLE_MAP = {"system": SystemMessage, "user": HumanMessage, "assistant": AIMessage}


class LLMController:
    """
    LLM控制器：基于 LangChain ChatOpenAI 的异步封装。
    暴露 .llm 属性供 LCEL 链直接使用，同时保留 chat/complete 接口。
    内置优先级任务调度器，支持并发批量请求、超时控制与指数退避重试。
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = None,
        model: str = "gpt-3.5-turbo",
        max_concurrency: int = 5,
        max_retries: int = 3,
        timeout: float = 600.0
    ):
        """
        :param api_key: OpenAI API 密钥
        :param base_url: 可选的自定义代理地址
        :param model: 使用的模型名称
        :param max_concurrency: 最大并发原子请求数（worker 数量）
        :param max_retries: 单个原子请求的最大重试次数
        :param timeout: 单次原子调用的超时秒数
        """
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._timeout = timeout
        self._llm: Optional[ChatOpenAI] = None
        self._scheduler = AsyncJobScheduler(max_concurrency, max_retries, timeout)

    async def _connect_async(self):
        """使用轻量 HTTP 探测验证连通性，然后初始化 ChatOpenAI 实例。

        使用 httpx 直接发送原始 HTTP 请求而非 OpenAI SDK，
        避免第三方代理因返回非标准格式导致 SDK 解析失败。
        """
        if self._llm is not None:
            return self

        try:
            # 连通性探测：直接发 HTTP GET，不依赖 SDK 解析响应体
            probe_url = (self._base_url or "https://api.openai.com/v1").rstrip("/") + "/models"
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    probe_url,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )
            # 只要 HTTP 层面能联通（包括 401/403），视为网络可达
            if resp.status_code == 401:
                raise AuthenticationError(
                    message="API Key 无效（HTTP 401）",
                    response=resp,  # type: ignore[arg-type]
                    body=None,
                )

            # 初始化 LangChain ChatOpenAI，注入 request_timeout 确保 LCEL 链调用也受超时控制
            kwargs = {"api_key": self._api_key, "model": self._model, "request_timeout": self._timeout}
            if self._base_url:
                kwargs["base_url"] = self._base_url
            self._llm = ChatOpenAI(**kwargs)

            await self._scheduler.start()

            base_url_display = self._base_url or "https://api.openai.com/v1"
            logger.info("成功连接到 OpenAI API (base_url: %s, status: %d)", base_url_display, resp.status_code)
            return self

        except AuthenticationError as e:
            logger.error("OpenAI API 认证失败，请检查你的 API Key: %s", str(e))
            raise ConnectionError(f"OpenAI API 认证失败: {e}")
        except (httpx.ConnectError, httpx.TimeoutException) as e:
            logger.error("OpenAI API 连接失败: %s", str(e), exc_info=True)
            raise ConnectionError(f"OpenAI API 连接失败: {e}")
        except Exception as e:
            logger.error("OpenAI API 初始化时发生未知错误: %s", str(e), exc_info=True)
            raise ConnectionError(f"初始化失败: {e}")

    def __await__(self):
        """支持直接 await 实例，使其在创建时就能异步连接"""
        return self._connect_async().__await__()

    @property
    def llm(self) -> ChatOpenAI:
        """暴露底层 ChatOpenAI 实例，供 LCEL 链构建使用"""
        if self._llm is None:
            raise ConnectionError("LLM 未连接，请先 await 实例")
        return self._llm

    @property
    def is_connected(self) -> bool:
        return self._llm is not None

    @property
    def model(self) -> str:
        return self._model

    async def close(self):
        """停止调度器并重置控制器状态"""
        await self._scheduler.stop()
        self._llm = None
        logger.info("LLM 控制器已重置。")

    async def __aenter__(self):
        if not self.is_connected:
            await self._connect_async()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    async def schedule_batch(
        self,
        task_fns: list,
        priority: Optional[int] = None,
        timeout: Optional[float] = None,
    ) -> list:
        """
        提交一批原子任务（LCEL chain.ainvoke 工厂函数）到调度器并发执行。
        :param task_fns: 可重复调用的异步工厂函数列表
        :param priority: 优先级（越小越优先），默认 len(task_fns)
        :param timeout: 单次原子调用超时秒数，None 时使用控制器全局默认值
        :return: 与 task_fns 等长的结果列表，失败位置为 FailedRequest
        """
        if self._llm is None:
            raise ConnectionError("LLM 客户端未连接")
        return await self._scheduler.submit(task_fns, priority, timeout)

    async def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 1000,
        **kwargs
    ) -> str:
        """
        异步聊天补全方法（兼容旧接口）
        :param messages: 消息列表，格式为 [{"role": "user", "content": "..."}]
        :param temperature: 温度参数
        :param max_tokens: 最大生成token数
        :return: 模型返回的内容
        """
        if self._llm is None:
            raise ConnectionError("LLM 客户端未连接")

        lc_messages = [_ROLE_MAP.get(m["role"], HumanMessage)(m["content"]) for m in messages]
        bound_llm = self._llm.bind(temperature=temperature, max_tokens=max_tokens)

        try:
            result = await bound_llm.ainvoke(lc_messages)
            content = result.content
            logger.debug("LLM 响应成功，返回内容长度: %d", len(content))
            return content
        except APIError as e:
            logger.error("OpenAI API 调用失败: %s", str(e), exc_info=True)
            raise
        except Exception as e:
            logger.error("LLM 调用发生未知错误: %s", str(e), exc_info=True)
            raise

    async def chat_stream(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 1000,
        **kwargs
    ) -> AsyncIterator[str]:
        """
        流式聊天补全方法，逐 token 产出内容片段。
        :param messages: 消息列表，格式为 [{"role": "user", "content": "..."}]
        :param temperature: 温度参数
        :param max_tokens: 最大生成token数
        :return: 异步迭代器，每次 yield 一个字符串片段
        """
        if self._llm is None:
            raise ConnectionError("LLM 客户端未连接")

        lc_messages = [_ROLE_MAP.get(m["role"], HumanMessage)(m["content"]) for m in messages]
        bound_llm = self._llm.bind(temperature=temperature, max_tokens=max_tokens)

        try:
            async for chunk in bound_llm.astream(lc_messages):
                if chunk.content:
                    yield chunk.content
        except APIError as e:
            logger.error("LLM 流式调用失败: %s", str(e), exc_info=True)
            raise
        except Exception as e:
            logger.error("LLM 流式调用发生未知错误: %s", str(e), exc_info=True)
            raise
