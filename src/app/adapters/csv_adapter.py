"""CSV 数据源适配器"""

import logging
from typing import List, Optional
import csv

from .base import BaseAdapter

logger = logging.getLogger(__name__)

# 编码自动检测优先级列表
_ENCODING_CANDIDATES = [
    "utf-8-sig",
    "utf-8",
    "gbk",
    "gb2312",
    "gb18030",
    "big5",
    "latin-1",  # 最后兜底：latin-1 不会抛 UnicodeDecodeError
]


def _detect_encoding(file_path: str, hint: str) -> str:
    """依次尝试候选编码，返回第一个能成功读取整个文件的编码。

    优先尝试调用方指定的 hint 编码；若所有候选都失败则返回 'latin-1'（永远不会
    抛出 UnicodeDecodeError，但可能产生乱码——调用方自行决定是否接受）。
    """
    # 把 hint 放在最前面（不重复）
    candidates = [hint] + [e for e in _ENCODING_CANDIDATES if e != hint]

    for enc in candidates:
        try:
            with open(file_path, "r", encoding=enc, newline="") as f:
                f.read()
            logger.debug("文件 %s 使用编码 %s 读取成功", file_path, enc)
            return enc
        except (UnicodeDecodeError, LookupError):
            continue

    # 兜底：latin-1 永远不会失败
    return "latin-1"


class CsvAdapter(BaseAdapter):
    """CSV 数据源适配器

    将每行数据转换为句子，所有列元素用逗号连接
    例如：列1 | 列2 | 列3 → "列1,列2,列3。"

    编码处理策略：
    1. 优先使用调用方指定的 encoding 参数（默认 utf-8-sig）。
    2. 若指定编码失败，自动按候选列表（utf-8 / gbk / gb18030 / …）依次重试。
    3. 全部候选失败后使用 latin-1 兜底，确保文件始终可读。
    """

    def __init__(
        self,
        file_path: str,
        head_column: Optional[str] = None,
        relation_column: Optional[str] = None,
        tail_column: Optional[str] = None,
        head_column_index: int = 0,
        relation_column_index: int = 1,
        tail_column_index: int = 2,
        encoding: str = "utf-8-sig"
    ):
        """
        :param file_path: CSV 文件路径
        :param head_column: 头实体列名（优先使用列名）
        :param relation_column: 关系列名
        :param tail_column: 尾实体列名
        :param head_column_index: 头实体列索引（当列名未指定时使用）
        :param relation_column_index: 关系列索引
        :param tail_column_index: 尾实体列索引
        :param encoding: 首选文件编码，失败时自动降级
        """
        super().__init__(file_path)
        self._head_column = head_column
        self._relation_column = relation_column
        self._tail_column = tail_column
        self._head_column_index = head_column_index
        self._relation_column_index = relation_column_index
        self._tail_column_index = tail_column_index
        self._encoding = encoding

    def to_sentences(self) -> List[str]:
        """将 CSV 数据转换为句子堆叠"""
        encoding = _detect_encoding(self._file_path, self._encoding)
        if encoding != self._encoding:
            logger.warning(
                "指定编码 %s 读取失败，自动切换为 %s: %s",
                self._encoding, encoding, self._file_path
            )

        sentences = []
        try:
            with open(self._file_path, "r", encoding=encoding, errors="replace", newline="") as f:
                reader = csv.reader(f)
                for row in reader:
                    try:
                        values = [cell.strip() for cell in row if cell.strip()]
                        if values:
                            sentence = f"{','.join(values)}。"
                            sentences.append(sentence)
                            logger.debug("生成句子: %s", sentence)
                        else:
                            logger.debug("跳过空行")
                    except Exception as e:
                        logger.warning("处理行时出错: %s, 错误: %s", row, str(e))
                        continue
        except Exception as e:
            logger.error("读取 CSV 文件失败: %s", str(e), exc_info=True)
            raise

        return sentences
