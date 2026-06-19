"""关系发现器（局部识别）"""

import logging
from typing import List, Optional, Set

from langchain_core.runnables import Runnable

from ..llm.prompts import get_prompt_manager
from ..utils import FailedRequest, ProgressLogger
from .types import RelationDiscoveryResult

logger = logging.getLogger(__name__)


class RelationDiscoverer:
    """关系发现器：从文本中发现关系类型"""

    def __init__(self, llm_controller):
        self._llm = llm_controller
        self._prompt_manager = get_prompt_manager()
        self._chain: Optional[Runnable] = None

    def _get_chain(self) -> Runnable:
        """懒初始化 LCEL 链（依赖已连接的 LLM）"""
        if self._chain is None:
            self._chain = self._prompt_manager.build_json_chain(
                "relation_discovery", self._llm.llm
            )
        return self._chain

    async def discover_from_text(
        self,
        text: str,
        prompt_name: str = "relation_discovery"
    ) -> RelationDiscoveryResult:
        """
        从文本中发现关系类型
        :param text: 输入文本
        :param prompt_name: 使用的提示词名称
        :return: 关系发现结果
        """
        logger.debug("开始从文本中发现关系，文本长度: %d", len(text))

        try:
            relations_data = await self._get_chain().ainvoke({"text": text})
            return self._parse_relations_data(relations_data)
        except Exception as e:
            logger.error("关系发现失败: %s", str(e), exc_info=True)
            raise

    def _parse_relations_data(self, relations_data) -> RelationDiscoveryResult:
        """将 LLM 原始响应解析为 RelationDiscoveryResult"""
        if isinstance(relations_data, dict) and "relations" in relations_data:
            relations_data = relations_data["relations"]
        if not isinstance(relations_data, list):
            logger.warning("JSON响应格式不符合预期，返回空结果")
            relations_data = []

        relations = [str(item) for item in relations_data if isinstance(item, str)]
        unique_relations = list(set(relations))
        return RelationDiscoveryResult(
            relations=relations,
            unique_relations=unique_relations,
            total_count=len(relations)
        )

    async def discover_from_sentences(
        self,
        sentences: List[str],
        prompt_name: str = "relation_discovery",
        batch_size: int = 15,
    ) -> RelationDiscoveryResult:
        """
        从句子列表中发现关系类型（并发批量处理，逐批次输出进度）
        :param sentences: 句子列表
        :param prompt_name: 使用的提示词名称
        :param batch_size: 每批处理的句子数量（每批为一个原子请求）
        :return: 关系发现结果
        """
        valid_sentences = [s for s in sentences if s and s.strip()]
        logger.info(
            "开始从 %d 个句子中发现关系（过滤后: %d，批次大小: %d）",
            len(sentences), len(valid_sentences), batch_size
        )

        # 构建所有批次文本
        batch_texts = []
        for start in range(0, len(valid_sentences), batch_size):
            batch = valid_sentences[start:start + batch_size]
            combined = "\n".join(f"{i+1}. {s}" for i, s in enumerate(batch))
            batch_texts.append(combined)

        total_batches = len(batch_texts)
        logger.info("共 %d 个原子请求，提交至 LLM 调度器", total_batches)

        # 用闭包包装每个原子请求，完成时即时输出进度日志
        chain = self._get_chain()

        async def _invoke_and_log(idx: int, text: str):
            """执行单个批次并即时记录结果"""
            raw = await chain.ainvoke({"text": text})
            result = self._parse_relations_data(raw)
            sample = ", ".join(result.relations[:5])
            suffix = "..." if len(result.relations) > 5 else ""
            logger.info(
                "批次 %d/%d 完成: 发现 %d 个关系 [%s%s]",
                idx + 1, total_batches, len(result.relations), sample, suffix
            )
            return result

        task_fns = [
            lambda i=i, t=text: _invoke_and_log(i, t)
            for i, text in enumerate(batch_texts)
        ]
        raw_results = await self._llm.schedule_batch(task_fns, timeout=600)

        # 收集结果（跳过失败的原子请求）
        all_relations: Set[str] = set()
        for i, raw in enumerate(raw_results):
            if isinstance(raw, FailedRequest):
                logger.warning(
                    "批次 %d/%d 关系发现失败（%d 次重试），已跳过: %s",
                    i + 1, total_batches, raw.attempts, raw.error
                )
            else:
                all_relations.update(raw.relations)

        unique_relations = sorted(list(all_relations))
        result = RelationDiscoveryResult(
            relations=list(all_relations),
            unique_relations=unique_relations,
            total_count=len(all_relations)
        )

        logger.info("句子列表关系发现完成，共 %d 个唯一关系", len(unique_relations))

        return result
