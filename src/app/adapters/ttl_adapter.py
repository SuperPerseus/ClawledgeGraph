"""TTL (Turtle) 数据源适配器"""

import logging
import re
from typing import List

from .base import BaseAdapter

logger = logging.getLogger(__name__)

# 匹配 Turtle 前缀 / 基址声明（@prefix / PREFIX / @base / BASE）
_SKIP_PATTERN = re.compile(
    r"^\s*(?:@prefix|PREFIX|@base|BASE)\s+", re.IGNORECASE
)


class TtlAdapter(BaseAdapter):
    """TTL (Turtle RDF) 数据源适配器

    以空行为分隔符将文件切分为独立的文本块，
    每个块即一个完整的 Turtle 声明（可能跨多行），
    跳过前缀 / 基址声明和纯注释块后，
    将剩余块各自压缩为单行句子输出。
    """

    def __init__(
        self,
        file_path: str,
        encoding: str = "utf-8",
    ):
        """
        :param file_path: TTL 文件路径
        :param encoding: 文件编码，默认 utf-8
        """
        super().__init__(file_path)
        self._encoding = encoding

    def to_sentences(self) -> List[str]:
        """将 TTL 文件解析为句子列表

        解析规则：
        1. 按空行拆分为文本块（一个或多个连续空行均视为分隔）
        2. 跳过前缀 / 基址声明块（@prefix / PREFIX / @base / BASE）
        3. 跳过纯注释块（所有非空行均以 # 开头）
        4. 将块内多行压缩为单行，保留完整语义
        """
        sentences: List[str] = []

        try:
            with open(self._file_path, "r", encoding=self._encoding) as f:
                content = f.read()

            # 按一个或多个连续空行拆分
            blocks = re.split(r"\n\s*\n", content)

            for block in blocks:
                # 去除块首尾空白
                block = block.strip()
                if not block:
                    continue

                # 跳过前缀 / 基址声明
                if _SKIP_PATTERN.match(block):
                    continue

                # 跳过纯注释块
                lines = block.splitlines()
                if all(line.strip().startswith("#") for line in lines if line.strip()):
                    continue

                # 多行压缩为单行
                sentence = " ".join(block.split())
                if sentence:
                    sentences.append(sentence)
                    logger.debug("解析 TTL 条目: %s", sentence[:80])

        except UnicodeDecodeError as e:
            logger.error("TTL 文件编码错误: %s", str(e), exc_info=True)
            raise ValueError(f"TTL 文件编码错误: {e}")
        except Exception as e:
            logger.error("读取 TTL 文件失败: %s", str(e), exc_info=True)
            raise

        return sentences
