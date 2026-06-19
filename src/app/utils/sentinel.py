"""失败请求哨兵类型"""

from dataclasses import dataclass


@dataclass
class FailedRequest:
    """
    表示一个原子请求在耗尽重试次数后仍失败的哨兵值。
    与正常结果混入列表中返回，下游逻辑负责识别并跳过。
    """
    error: Exception
    attempts: int

    def __str__(self) -> str:
        return f"FailedRequest(attempts={self.attempts}, error={self.error!r})"
