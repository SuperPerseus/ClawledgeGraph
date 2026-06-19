"""数据源适配器基类"""

import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)


class BaseAdapter(ABC):
    """数据源适配器基类"""

    def __init__(self, file_path: str):
        """
        :param file_path: 数据源文件路径
        """
        self._file_path = Path(file_path)
        self._validate_file()

    def _validate_file(self):
        """验证文件是否存在"""
        if not self._file_path.exists():
            logger.error("文件不存在: %s", self._file_path)
            raise FileNotFoundError(f"文件不存在: {self._file_path}")

        logger.debug("数据源文件验证通过: %s", self._file_path)

    @abstractmethod
    def to_sentences(self) -> List[str]:
        """
        将数据源转换为句子堆叠
        :return: 句子列表
        """
        pass

    def read(self) -> List[str]:
        """
        读取并转换为句子（便捷方法）
        :return: 句子列表
        """
        logger.info("开始读取数据源: %s", self._file_path)
        sentences = self.to_sentences()
        logger.info("成功读取 %d 个句子", len(sentences))
        return sentences

    @property
    def file_path(self) -> Path:
        """获取文件路径"""
        return self._file_path
