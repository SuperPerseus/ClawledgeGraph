"""JSON 数据源适配器"""

import logging
from typing import List, Any, Optional, Dict
import json

from .base import BaseAdapter

logger = logging.getLogger(__name__)


class JsonAdapter(BaseAdapter):
    """JSON 数据源适配器

    灵活提取 JSON 中的文本内容
    支持从数组中提取指定字段的值，或从对象中提取
    """

    def __init__(
        self,
        file_path: str,
        text_field: Optional[str] = None,
        encoding: str = "utf-8"
    ):
        """
        :param file_path: JSON 文件路径
        :param text_field: 要提取的文本字段名，如果为 None 则尝试自动推断
        :param encoding: 文件编码
        """
        super().__init__(file_path)
        self._text_field = text_field
        self._encoding = encoding
        self._data = None

    def _load_data(self) -> Any:
        """加载 JSON 数据"""
        if self._data is None:
            try:
                with open(self._file_path, "r", encoding=self._encoding) as f:
                    self._data = json.load(f)
                logger.debug("JSON 数据加载成功")
            except json.JSONDecodeError as e:
                logger.error("JSON 解析错误: %s", str(e), exc_info=True)
                raise ValueError(f"JSON 解析错误: {e}")
            except Exception as e:
                logger.error("读取 JSON 文件失败: %s", str(e), exc_info=True)
                raise

        return self._data

    def _extract_from_list(self, data_list: List[Dict[str, Any]]) -> List[str]:
        """从对象列表中提取文本"""
        sentences = []

        if not data_list:
            return sentences

        # 确定要提取的字段
        if self._text_field:
            field = self._text_field
        else:
            # 自动推断：选择第一个非空的字符串字段
            first_item = data_list[0]
            for key, value in first_item.items():
                if isinstance(value, str) and value.strip():
                    field = key
                    logger.info("自动推断文本字段: %s", field)
                    break
            else:
                logger.warning("无法推断文本字段，将使用第一个字段")
                field = list(first_item.keys())[0]

        # 提取文本
        for item in data_list:
            text = item.get(field, "")
            if isinstance(text, str):
                text = text.strip()
                if text:
                    sentences.append(text)
                    logger.debug("提取文本: %s", text[:50])
            else:
                logger.warning("字段 '%s' 的值不是字符串: %s", field, item)

        return sentences

    def to_sentences(self) -> List[str]:
        """将 JSON 数据转换为句子堆叠"""
        data = self._load_data()
        sentences = []

        if isinstance(data, list):
            # 如果是数组，尝试从对象中提取文本
            if data and isinstance(data[0], dict):
                sentences = self._extract_from_list(data)
            else:
                # 直接是字符串数组
                for item in data:
                    if isinstance(item, str):
                        text = item.strip()
                        if text:
                            sentences.append(text)
                            logger.debug("提取文本: %s", text[:50])

        elif isinstance(data, dict):
            # 如果是对象，查找包含数组的字段
            for key, value in data.items():
                if isinstance(value, list):
                    if value and isinstance(value[0], dict):
                        extracted = self._extract_from_list(value)
                        sentences.extend(extracted)
                    elif value and isinstance(value[0], str):
                        for item in value:
                            text = item.strip()
                            if text:
                                sentences.append(text)

        else:
            logger.warning("JSON 数据格式不支持，期望是数组或对象")

        return sentences
