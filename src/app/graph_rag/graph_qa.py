"""图谱问答引擎：基于子图上下文的 LLM RAG 回答（含多轮对话）"""

import logging
from typing import AsyncIterator, List

from ..llm import LLMController, ChatMemory
from ..llm.prompts import get_prompt_manager

from .graph_retriever import GraphRetriever

logger = logging.getLogger(__name__)


class GraphQA:
    """
    图谱问答引擎：检索子图 → 构建上下文 → LLM 生成回答。
    内置 ChatMemory 维护多轮对话历史。
    """

    def __init__(self, retriever: GraphRetriever, llm: LLMController,
                 max_rounds: int = 20):
        """
        :param retriever: 图谱检索器
        :param llm: LLM 控制器
        :param max_rounds: 最大保留的对话轮次
        """
        self._retriever = retriever
        self._llm = llm
        self._prompt_manager = get_prompt_manager()
        self._memory = ChatMemory(max_rounds=max_rounds)

        # 通过公开接口加载 system prompt，不穿透访问 _loader
        system_prompt = self._prompt_manager.get_system_prompt("graph_qa") or ""
        self._memory.set_system(system_prompt)

    async def retrieve(self, question: str) -> List[dict]:
        """
        单独暴露检索步骤，便于外部并行调度。
        :param question: 用户问题
        :return: 去重后的三元组列表
        """
        return await self._retriever.retrieve(question)

    def reload_history(self, messages: List[dict]) -> None:
        """
        重置对话历史并从外部消息列表重建（不影响 system prompt）。
        每条消息为 {"role": "user"/"assistant", "content": "..."}。
        """
        self._memory.clear()
        for msg in messages:
            role = msg.get("role")
            content = msg.get("content", "")
            if role == "user":
                self._memory.add_user(content)
            elif role == "assistant":
                self._memory.add_assistant(content)

    def _build_user_content(
        self,
        question: str,
        triples: List[dict],
        personal_context: str,
    ) -> str:
        """拼接本轮 LLM 用户消息：个人档案 + 知识图谱上下文 + 用户问题。"""
        context_parts = []

        if personal_context:
            context_parts.append("## 用户个人档案（重点关注）\n\n" + personal_context)
            logger.info("包含个人档案上下文，长度: %d", len(personal_context))

        if triples:
            kg_context = self._format_context(triples)
            context_parts.append("## 知识图谱上下文\n\n" + kg_context)
            logger.info("构建知识图谱上下文完成，包含 %d 条三元组", len(triples))
        else:
            logger.info("未检索到相关子图")

        if context_parts:
            return "\n\n".join(context_parts) + f"\n\n## 用户问题\n\n{question}"
        return question

    async def answer_with_triples(
        self, question: str, triples: List[dict], personal_context: str = ""
    ) -> str:
        """
        基于已检索到的三元组和个人档案上下文生成回答（跳过检索步骤）。
        :param question: 用户问题
        :param triples: 已检索到的图谱三元组列表
        :param personal_context: 个人档案上下文（可选）
        :return: LLM 生成的回答
        """
        user_content = self._build_user_content(question, triples, personal_context)
        logger.debug("LLM 上下文 (%d chars): %s…", len(user_content), user_content[:300])

        self._memory.add_user(user_content)
        messages = self._memory.get_messages()
        logger.debug("发送 %d 条消息到 LLM", len(messages))

        answer = await self._llm.chat(messages, temperature=0.3, max_tokens=2000)
        self._memory.add_assistant(answer)
        logger.info("LLM 回答完成，长度: %d", len(answer))
        return answer

    async def stream_with_triples(
        self, question: str, triples: List[dict], personal_context: str = ""
    ) -> AsyncIterator[str]:
        """
        流式版本：基于已检索到的三元组生成回答，逐 token 产出内容片段。
        :param question: 用户问题
        :param triples: 已检索到的图谱三元组列表
        :param personal_context: 个人档案上下文（可选）
        :return: 异步迭代器，每次 yield 一个字符串片段
        """
        user_content = self._build_user_content(question, triples, personal_context)

        self._memory.add_user(user_content)
        messages = self._memory.get_messages()
        logger.debug("[流式] 发送 %d 条消息到 LLM", len(messages))

        full_answer_parts = []
        async for chunk in self._llm.chat_stream(messages, temperature=0.3, max_tokens=2000):
            full_answer_parts.append(chunk)
            yield chunk

        full_answer = "".join(full_answer_parts)
        self._memory.add_assistant(full_answer)
        logger.info("[流式] LLM 回答完成，长度: %d", len(full_answer))

    async def ask(self, question: str, personal_context: str = "") -> str:
        """
        基于知识图谱回答用户问题（便捷方法，串行执行检索+回答）。
        若需并行化个人档案读取与图谱检索，请在外部使用 retrieve + answer_with_triples。
        :param question: 用户问题
        :param personal_context: 个人档案上下文（可选）
        :return: LLM 生成的回答
        """
        logger.info("=" * 60)
        logger.info("收到问题: %s（当前对话轮次: %d）", question, self._memory.round_count)

        triples = await self.retrieve(question)
        return await self.answer_with_triples(question, triples, personal_context)

    def clear_history(self):
        """清空对话历史"""
        self._memory.clear()

    @staticmethod
    def _format_context(triples: List[dict]) -> str:
        """
        将三元组列表格式化为 LLM 可读的文本上下文。
        :param triples: 三元组列表
        :return: 格式化后的文本
        """
        lines = [
            f"- ({t['head']}[{t['head_type']}]) --[{t['relation']}]--> ({t['tail']}[{t['tail_type']}])"
            for t in triples
        ]
        return "\n".join(lines)
