"""对话历史管理器：维护多轮对话的消息列表"""

import logging
from typing import List, Dict
from collections import deque

logger = logging.getLogger(__name__)


class ChatMemory:
    """
    对话历史管理器。
    维护一个固定长度的消息队列，自动淘汰最早的对话轮次。
    system 消息始终保留在最前面，不计入轮次限制。
    """

    def __init__(self, max_rounds: int = 20):
        """
        :param max_rounds: 最大保留的对话轮次（一问一答算一轮）
        """
        self._max_rounds = max_rounds
        self._system_message: str | None = None
        self._history: deque[Dict[str, str]] = deque()

    def set_system(self, content: str):
        """设置 system 消息（覆盖式）"""
        self._system_message = content

    def add_user(self, content: str):
        """添加用户消息"""
        self._history.append({"role": "user", "content": content})
        self._trim()

    def add_assistant(self, content: str):
        """添加助手回复"""
        self._history.append({"role": "assistant", "content": content})

    def get_messages(self) -> List[Dict[str, str]]:
        """
        获取完整的消息列表（含 system + 历史）。
        :return: 消息字典列表
        """
        messages = []
        if self._system_message:
            messages.append({"role": "system", "content": self._system_message})
        messages.extend(self._history)
        return messages

    def clear(self):
        """清空对话历史（保留 system 消息）"""
        self._history.clear()
        logger.info("对话历史已清空")

    @property
    def round_count(self) -> int:
        """当前对话轮次数"""
        return sum(1 for m in self._history if m["role"] == "user")

    def _trim(self):
        """
        淘汰最早的对话轮次，保持不超过 max_rounds。
        每次循环必须弹出至少一条消息，防止在 history 顺序异常时死循环。
        """
        while self.round_count > self._max_rounds:
            if not self._history:
                break
            # 弹出最早的 user 消息
            if self._history[0]["role"] == "user":
                self._history.popleft()
            else:
                # history 首条不是 user（异常情况），直接弹出避免死循环
                self._history.popleft()
                continue
            # 紧随其后的 assistant 消息一并弹出（保证成对淘汰）
            if self._history and self._history[0]["role"] == "assistant":
                self._history.popleft()
