"""三元组提取器"""

import logging
from typing import List, Optional

from langchain_core.runnables import Runnable

from ..llm.prompts import get_prompt_manager
from ..utils import FailedRequest, ProgressLogger
from .types import Triple, TripleExtractionResult, EntityType

logger = logging.getLogger(__name__)


class TripleExtractor:
    """基于大模型的三元组提取器"""

    def __init__(self, llm_controller):
        self._llm = llm_controller
        self._prompt_manager = get_prompt_manager()
        self._chain: Optional[Runnable] = None

    def _get_chain(self) -> Runnable:
        """懒初始化 LCEL 链（依赖已连接的 LLM）"""
        if self._chain is None:
            self._chain = self._prompt_manager.build_json_chain(
                "triple_extraction", self._llm.llm
            )
        return self._chain

    async def extract_from_text(
        self,
        text: str,
        prompt_name: str = "triple_extraction"
    ) -> TripleExtractionResult:
        """
        从文本中提取三元组
        :param text: 输入文本
        :param prompt_name: 使用的提示词名称
        :return: 三元组提取结果
        """
        logger.debug("开始从文本中提取三元组，文本长度: %d", len(text))

        try:
            triples_data = await self._get_chain().ainvoke({"text": text})
            return self._parse_triples_data(triples_data, text)
        except Exception as e:
            logger.error("三元组提取失败: %s", str(e), exc_info=True)
            raise

    def _parse_triples_data(self, triples_data, source_text: str) -> TripleExtractionResult:
        """将 LLM 原始响应解析为 TripleExtractionResult"""
        if isinstance(triples_data, dict) and "triples" in triples_data:
            triples_data = triples_data["triples"]
        if not isinstance(triples_data, list):
            logger.warning("JSON响应格式不符合预期，返回空结果")
            triples_data = []

        triples = []
        for triple_data in triples_data:
            try:
                triple = Triple(
                    head=triple_data["head"],
                    head_type=EntityType(triple_data["head_type"]),
                    relation=triple_data["relation"],
                    tail=triple_data["tail"],
                    tail_type=EntityType(triple_data["tail_type"]),
                    confidence=triple_data.get("confidence", 1.0),
                    source=source_text
                )
                triples.append(triple)
            except (KeyError, ValueError) as e:
                logger.warning("跳过无效的三元组数据: %s, 错误: %s", triple_data, str(e))

        by_confidence = {
            "high": [t for t in triples if t.confidence >= 0.8],
            "medium": [t for t in triples if 0.5 <= t.confidence < 0.8],
            "low": [t for t in triples if t.confidence < 0.5]
        }
        return TripleExtractionResult(
            triples=triples,
            total_count=len(triples),
            by_confidence=by_confidence
        )

    async def extract_from_sentences(
        self,
        sentences: List[str],
        prompt_name: str = "triple_extraction",
        batch_size: int = 15,
    ) -> TripleExtractionResult:
        """
        从句子列表中提取三元组（并发批量处理，逐批次输出进度）
        :param sentences: 句子列表
        :param prompt_name: 使用的提示词名称
        :param batch_size: 每批处理的句子数量（每批为一个原子请求）
        :return: 三元组提取结果
        """
        valid_sentences = [s for s in sentences if s and s.strip()]
        logger.info(
            "开始从 %d 个句子中提取三元组（过滤后: %d，批次大小: %d）",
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
        all_triples = []
        progress = ProgressLogger(total_batches, "三元组提取", logger)

        async def _invoke_and_log(idx: int, text: str):
            """执行单个批次并即时记录结果"""
            raw = await chain.ainvoke({"text": text})
            result = self._parse_triples_data(raw, text)
            count = len(result.triples)
            # 输出 LLM 返回的三元组摘要
            sample = ", ".join(
                f"({t.head}-{t.relation}-{t.tail})" for t in result.triples[:3]
            )
            suffix = "..." if count > 3 else ""
            logger.info(
                "批次 %d/%d 完成: 提取到 %d 个三元组 %s%s",
                idx + 1, total_batches, count, sample, suffix
            )
            return result

        task_fns = [
            lambda i=i, t=text: _invoke_and_log(i, t)
            for i, text in enumerate(batch_texts)
        ]
        raw_results = await self._llm.schedule_batch(task_fns, timeout=600)

        # 收集结果（跳过失败的原子请求）
        for i, raw in enumerate(raw_results):
            if isinstance(raw, FailedRequest):
                logger.warning(
                    "批次 %d/%d 提取失败（%d 次重试），已跳过: %s",
                    i + 1, total_batches, raw.attempts, raw.error
                )
            else:
                all_triples.extend(raw.triples)

        by_confidence = {
            "high": [t for t in all_triples if t.confidence >= 0.8],
            "medium": [t for t in all_triples if 0.5 <= t.confidence < 0.8],
            "low": [t for t in all_triples if t.confidence < 0.5]
        }

        final_result = TripleExtractionResult(
            triples=all_triples,
            total_count=len(all_triples),
            by_confidence=by_confidence
        )

        logger.info("句子列表提取完成，共 %d 个三元组", len(all_triples))

        return final_result
