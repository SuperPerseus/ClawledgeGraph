"""TXT 数据源适配器"""

import logging
from typing import List

from .base import BaseAdapter

logger = logging.getLogger(__name__)


class TxtAdapter(BaseAdapter):
    """TXT 数据源适配器

    TXT 文件通常已经有语序意义的文本，直接按行或段落分割
    """

    def __init__(
        self,
        file_path: str,
        delimiter: str = "\n",
        encoding: str = "utf-8"
    ):
        """
        :param file_path: TXT 文件路径
        :param delimiter: 分隔符，默认换行符
        :param encoding: 文件编码
        """
        super().__init__(file_path)
        self._delimiter = delimiter
        self._encoding = encoding

    def to_sentences(self) -> List[str]:
        """将 TXT 数据转换为句子堆叠"""
        sentences = []

        try:
            with open(self._file_path, "r", encoding=self._encoding) as f:
                content = f.read()

            # 按分隔符分割
            raw_sentences = content.split(self._delimiter)

            for raw in raw_sentences:
                sentence = raw.strip()
                if sentence:  # 跳过空行
                    sentences.append(sentence)
                    logger.debug("处理句子: %s", sentence[:50])

        except UnicodeDecodeError as e:
            logger.error("TXT 文件编码错误: %s", str(e), exc_info=True)
            raise ValueError(f"TXT 文件编码错误: {e}")
        except Exception as e:
            logger.error("读取 TXT 文件失败: %s", str(e), exc_info=True)
            raise

        return sentences
