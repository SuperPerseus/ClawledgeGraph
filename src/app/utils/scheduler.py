"""异步优先级任务调度器"""

import asyncio
import heapq
import logging
from typing import Any, Callable, List, Optional

from .sentinel import FailedRequest

logger = logging.getLogger(__name__)


class AsyncJobScheduler:
    """
    异步优先级任务调度器。

    调度策略：SJF（最短作业优先）
    - 调用层一次性提交一批原子任务（task_fns），批次大小即优先级依据
    - 每个原子任务单独入队，任务数少的批次优先级更高，优先获得 worker
    - N 个 worker 协程共享优先队列，worker 数量即最大并发数
    - 单个原子任务失败时执行指数退避重试，耗尽后返回 FailedRequest 哨兵

    入队格式：(priority, seq, task_fn, future, timeout)
    - priority：批次任务总数（越小越优先）
    - seq：提交序号（同优先级时 FIFO）
    - timeout：该任务的超时秒数（submit 时确定，可覆盖全局默认值）
    """

    def __init__(
        self,
        max_concurrency: int = 5,
        max_retries: int = 3,
        timeout: float = 600.0
    ):
        """
        :param max_concurrency: 最大并发数（worker 数量）
        :param max_retries: 单个原子任务的最大重试次数
        :param timeout: 单次原子调用的超时秒数
        """
        self._max_concurrency = max_concurrency
        self._max_retries = max_retries
        self._timeout = timeout

        # 优先队列内部用 heapq 管理（asyncio.PriorityQueue 不支持 peek）
        self._heap: List = []
        self._heap_lock = asyncio.Lock()
        self._heap_event = asyncio.Event()

        self._seq = 0
        self._workers: List[asyncio.Task] = []
        self._started = False

    async def start(self) -> None:
        """启动 N 个 worker 协程（幂等，只执行一次）"""
        if self._started:
            return
        self._started = True
        self._workers = [
            asyncio.create_task(self._worker(), name=f"scheduler-worker-{i}")
            for i in range(self._max_concurrency)
        ]
        logger.debug(
            "调度器启动，worker 数: %d，最大重试: %d，超时: %.1fs",
            self._max_concurrency, self._max_retries, self._timeout
        )

    async def stop(self) -> None:
        """取消所有 worker（由控制器 close() 调用）"""
        for task in self._workers:
            task.cancel()
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
        self._started = False
        logger.debug("调度器已停止")

    async def submit(
        self,
        task_fns: List[Callable[[], Any]],
        priority: Optional[int] = None,
        timeout: Optional[float] = None,
    ) -> List[Any]:
        """
        提交一批原子任务，等待全部完成后返回结果列表（保持提交顺序）。
        失败的原子任务在结果列表对应位置返回 FailedRequest 哨兵。

        :param task_fns: 可重复调用的异步工厂函数列表，每个对应一个原子请求
        :param priority: 优先级（越小越优先），默认取 len(task_fns)
        :param timeout: 单次原子调用超时秒数，None 时使用调度器全局默认值
        :return: 与 task_fns 等长的结果列表
        """
        if not self._started:
            await self.start()

        if not task_fns:
            return []

        effective_priority = priority if priority is not None else len(task_fns)
        effective_timeout = timeout if timeout is not None else self._timeout
        loop = asyncio.get_event_loop()
        futures = [loop.create_future() for _ in task_fns]

        async with self._heap_lock:
            for task_fn, future in zip(task_fns, futures):
                seq = self._seq
                self._seq += 1
                heapq.heappush(self._heap, (effective_priority, seq, task_fn, future, effective_timeout))

        self._heap_event.set()
        logger.debug("提交 %d 个原子请求（优先级: %d，超时: %.0fs）", len(task_fns), effective_priority, effective_timeout)

        return list(await asyncio.gather(*futures))

    async def _worker(self) -> None:
        """worker 主循环：从优先队列取任务并执行"""
        while True:
            # 等待有任务入队
            await self._heap_event.wait()

            item = None
            async with self._heap_lock:
                if self._heap:
                    item = heapq.heappop(self._heap)
                if not self._heap:
                    self._heap_event.clear()

            if item is None:
                continue

            _, _, task_fn, future, timeout = item
            if future.done():
                continue

            result = await self._execute_with_retry(task_fn, timeout)
            if not future.done():
                future.set_result(result)

    async def _execute_with_retry(self, task_fn: Callable[[], Any], timeout: float) -> Any:
        """
        执行单个原子任务，失败时指数退避重试。
        耗尽重试次数后返回 FailedRequest 哨兵（不抛出异常）。
        """
        last_error: Optional[Exception] = None

        for attempt in range(self._max_retries + 1):
            try:
                return await asyncio.wait_for(task_fn(), timeout=timeout)
            except asyncio.TimeoutError as e:
                last_error = e
                logger.warning(
                    "原子请求超时（第 %d/%d 次）", attempt + 1, self._max_retries + 1
                )
            except asyncio.CancelledError:
                raise
            except Exception as e:
                last_error = e
                logger.warning(
                    "原子请求失败（第 %d/%d 次）: %s", attempt + 1, self._max_retries + 1, e
                )

            if attempt < self._max_retries:
                wait = 2 ** attempt
                logger.debug("等待 %ds 后重试", wait)
                await asyncio.sleep(wait)

        logger.error(
            "原子请求耗尽 %d 次重试，返回 FailedRequest: %s",
            self._max_retries + 1, last_error
        )
        return FailedRequest(error=last_error, attempts=self._max_retries + 1)
