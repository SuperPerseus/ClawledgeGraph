"""进度记录器工具"""

import logging


class ProgressLogger:
    """进度记录器"""

    def __init__(self, total: int, operation: str, logger: logging.Logger = None):
        """
        :param total: 总任务数
        :param operation: 操作名称（用于日志）
        :param logger: 日志记录器（可选）
        """
        self._total = total
        self._operation = operation
        self._logger = logger or logging.getLogger(__name__)
        self._current = 0

    def update(self, increment: int = 1, message: str = ""):
        """更新进度"""
        self._current += increment
        progress_pct = (self._current / self._total * 100) if self._total > 0 else 100
        msg = f"{self._operation}: {self._current}/{self._total} ({progress_pct:.1f}%)"
        if message:
            msg += f" - {message}"
        self._logger.info(msg)

    @property
    def current(self) -> int:
        """获取当前进度"""
        return self._current

    @property
    def total(self) -> int:
        """获取总数"""
        return self._total
