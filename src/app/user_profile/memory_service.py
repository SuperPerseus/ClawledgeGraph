"""用户记忆服务：记忆整合、RAG检索"""

from __future__ import annotations
import asyncio
import logging
from typing import Any, Dict, List, TYPE_CHECKING
from uuid import UUID

from ..llm import LLMController
from ..llm.prompts import get_prompt_manager
from .memory_repo import MemoryRepo
from .models import MemoryIntegrationResult

if TYPE_CHECKING:
    from ..neo4j_driver import Neo4jController

logger = logging.getLogger(__name__)


class MemoryService:
    """用户记忆服务"""

    def __init__(
        self,
        memory_repo: MemoryRepo,
        neo4j_controller: "Neo4jController",
        llm_controller: LLMController,
        max_memory_limit: int = 100,
        max_return_tokens: int = 2000
    ):
        self._memory_repo = memory_repo
        self._neo4j = neo4j_controller
        self._llm = llm_controller
        self._prompt_manager = get_prompt_manager()
        self._max_memory_limit = max_memory_limit
        self._max_return_tokens = max_return_tokens

    async def extract_info(self, dialogue: str) -> Dict[str, Any]:
        """从对话提取用户健康信息（LLM 直接调用，无调度器）"""
        chain = self._prompt_manager.build_json_chain(
            "profile_info_extraction",
            self._llm.llm
        )
        result = await chain.ainvoke({"dialogue": dialogue})
        logger.info("信息提取完成，发现 %d 类信息", len(result))
        return result

    async def convert_to_triples(self, extracted_info: Dict[str, Any]) -> List[Dict[str, Any]]:
        """将健康信息转化为用户中心三元组（LLM 直接调用，无调度器）"""
        chain = self._prompt_manager.build_json_chain(
            "profile_triple_conversion",
            self._llm.llm
        )
        result = await chain.ainvoke({"info": extracted_info})
        triples = result if isinstance(result, list) else result.get("triples", [])
        logger.info("三元组转化完成，生成 %d 条三元组", len(triples))
        return triples

    async def integrate_memories(
        self,
        user_id: UUID,
        neo4j_label: str,
        new_triples: List[Dict[str, Any]]
    ) -> MemoryIntegrationResult:
        """
        记忆整合工作流：读取旧记忆 → LLM 决策遗忘/更新/添加 → 原子替换 Postgres → 并行重建 Neo4j + 写日志。
        """
        old_memories = await self._memory_repo.get_all_by_user(user_id)
        old_triples = [
            {
                "uuid": str(m["id"]),
                "head": m["head"],
                "head_type": m["head_type"],
                "relation": m["relation"],
                "tail": m["tail"],
                "tail_type": m["tail_type"],
                "confidence": m["confidence"]
            }
            for m in old_memories
        ]
        logger.info("读取现有记忆 %d 条", len(old_triples))

        chain = self._prompt_manager.build_json_chain(
            "profile_memory_integration",
            self._llm.llm
        )

        old_triples_str = self._format_triples_for_prompt(old_triples)
        new_triples_str = self._format_triples_for_prompt(new_triples)
        payload = {
            "old_triples": old_triples_str,
            "new_triples": new_triples_str,
            "max_memory_limit": self._max_memory_limit,
            "max_return_tokens": self._max_return_tokens,
        }

        result = await chain.ainvoke(payload)

        final_triples = result.get("final_triples", [])
        summary = result.get("summary", {})

        logger.info(
            "记忆整合完成: 遗忘=%d, 更新=%d, 新增=%d, 最终=%d",
            summary.get("forgotten_count", 0),
            summary.get("updated_count", 0),
            summary.get("added_count", 0),
            summary.get("final_count", len(final_triples))
        )

        # 全表删除 + 批量插入（事务保护）
        async with self._memory_repo.transaction() as conn:
            await self._memory_repo.delete_all_by_user(user_id, conn=conn)
            await self._memory_repo.insert_batch(user_id, final_triples, conn=conn)

        # 重建 Neo4j 子图与记录操作日志并行执行（两者无数据依赖）
        await asyncio.gather(
            self._rebuild_neo4j_subgraph(user_id, neo4j_label, final_triples),
            self._memory_repo.log_operation(
                user_id=user_id,
                forgotten=summary.get("forgotten_count", 0),
                updated=summary.get("updated_count", 0),
                added=summary.get("added_count", 0),
                final_count=len(final_triples),
            ),
        )

        return MemoryIntegrationResult(
            forgotten=summary.get("forgotten_count", 0),
            updated=summary.get("updated_count", 0),
            added=summary.get("added_count", 0),
            final_count=len(final_triples)
        )

    def _format_triples_for_prompt(self, triples: List[Dict]) -> str:
        """将三元组格式化为提示词可用的字符串"""
        lines = []
        for t in triples:
            line = f"- [{t.get('uuid', 'new')}] ({t['head']}[{t.get('head_type', 'Unknown')}]) --[{t['relation']}]--> ({t['tail']}[{t.get('tail_type', 'Unknown')}]) 置信度:{t.get('confidence', 1.0)}"
            lines.append(line)
        return "\n".join(lines) if lines else "（无）"

    async def _rebuild_neo4j_subgraph(
        self,
        user_id: UUID,
        neo4j_label: str,
        triples: List[Dict[str, Any]]
    ):
        """
        重建 Neo4j 用户子图。
        使用 UNWIND 批量写入，避免逐条 session.run 造成的结果未消费和性能问题。
        每条 Cypher 都通过 .consume() 确保服务端执行完毕。
        """
        async with self._neo4j.session() as session:
            # 1. 删除该用户标签下的所有节点和关系
            delete_result = await session.run(
                f"MATCH (n:{neo4j_label}) DETACH DELETE n"
            )
            await delete_result.consume()   # 必须消费，确保删除完成
            logger.info("删除 Neo4j 中用户 %s 的旧节点", user_id)

            if not triples:
                logger.info("没有新记忆需要写入 Neo4j")
                return

            # 2. 批量 MERGE 节点和关系（UNWIND 一次性写入，避免逐条 session.run）
            rows = [
                {
                    "head":       t["head"],
                    "head_type":  t.get("head_type", "Unknown"),
                    "tail":       t["tail"],
                    "tail_type":  t.get("tail_type", "Unknown"),
                    "relation":   t["relation"],
                    "confidence": t.get("confidence", 1.0),
                }
                for t in triples
            ]

            create_cypher = f"""
                UNWIND $rows AS row
                MERGE (h:Entity:{neo4j_label} {{name: row.head, entity_type: row.head_type}})
                MERGE (t:Entity:{neo4j_label} {{name: row.tail, entity_type: row.tail_type}})
                MERGE (h)-[r:REL {{name: row.relation}}]->(t)
                SET r.confidence = row.confidence
            """
            create_result = await session.run(create_cypher, rows=rows)
            await create_result.consume()   # 必须消费，确保写入完成

        logger.info("重建 Neo4j 子图完成，写入 %d 条关系", len(triples))

    async def delete_single_memory(
        self,
        user_id: UUID,
        memory_id: UUID,
        neo4j_label: str,
    ) -> bool:
        """
        删除单条记忆：先从 Postgres 删除，再从 Neo4j 移除对应三元组。

        为保持 Neo4j 子图一致性，删除后用剩余记忆全量重建子图。
        """
        # 1. 读取待删除记忆（用于日志和 Neo4j 清理信息）
        record = await self._memory_repo.get_by_id(memory_id, user_id)
        if not record:
            return False

        # 2. 从 Postgres 删除
        deleted = await self._memory_repo.delete_by_id(memory_id, user_id)
        if not deleted:
            return False

        # 3. 读取剩余记忆，全量重建 Neo4j 子图（保持一致性）
        remaining = await self.get_personal_memories(user_id)
        remaining_triples = [
            {
                "head": m["head"],
                "head_type": m["head_type"],
                "relation": m["relation"],
                "tail": m["tail"],
                "tail_type": m["tail_type"],
                "confidence": m["confidence"],
            }
            for m in remaining
        ]
        await self._rebuild_neo4j_subgraph(user_id, neo4j_label, remaining_triples)
        logger.info("删除记忆 %s 并重建 Neo4j 子图完成（用户 %s）", memory_id, user_id)
        return True

    async def clear_user_neo4j_subgraph(self, neo4j_label: str) -> None:
        """
        清空指定 Neo4j 标签下的全部节点和关系。
        用于用户被删除时彻底清理其个人子图。
        """
        if not neo4j_label:
            return
        async with self._neo4j.session() as session:
            result = await session.run(
                f"MATCH (n:{neo4j_label}) DETACH DELETE n"
            )
            await result.consume()
        logger.info("已清空 Neo4j 标签 %s 下的全部数据", neo4j_label)

    async def get_personal_memories(self, user_id: UUID) -> List[Dict[str, Any]]:
        """获取用户的全部记忆"""
        records = await self._memory_repo.get_all_by_user(user_id)
        return [
            {
                "id": str(r["id"]),
                "head": r["head"],
                "head_type": r["head_type"],
                "relation": r["relation"],
                "tail": r["tail"],
                "tail_type": r["tail_type"],
                "confidence": r["confidence"]
            }
            for r in records
        ]

    async def get_personal_context(self, user_id: UUID) -> str:
        """
        获取个人档案上下文文本（用于RAG增强）
        """
        memories = await self.get_personal_memories(user_id)
        if not memories:
            return ""

        lines = ["## 用户个人档案", ""]
        for m in memories:
            line = f"- ({m['head']}[{m['head_type']}]) --[{m['relation']}]--> ({m['tail']}[{m['tail_type']}])"
            lines.append(line)

        return "\n".join(lines)
