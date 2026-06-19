"""知识融合器：基于 PostgreSQL + pgvector 的实体/关系融合"""

import logging
from typing import List, Dict, Any, Optional
from uuid import UUID

from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.output_parsers import JsonOutputParser

from ..llm.prompts import get_prompt_manager
from ..utils import ProgressLogger, FailedRequest
from ..postgres_driver import PostgresController
from .types import Triple, EntityType
from .vector_controller import VectorController

logger = logging.getLogger(__name__)


class KnowledgeFusion:
    """知识融合与消歧处理器，使用 PostgreSQL + pgvector 管理向量和聚类状态"""

    def __init__(
        self,
        llm_controller,
        vector_controller: VectorController,
        db: PostgresController,
        pipeline_id: str,
        similarity_threshold: float = 0.8,
    ):
        self._llm = llm_controller
        self._vec = vector_controller
        self._db = db
        self._pipeline_id = pipeline_id
        self._similarity_threshold = similarity_threshold
        self._prompt_manager = get_prompt_manager()

    # ================================================================
    # 实体融合
    # ================================================================

    async def fuse_entities(
        self,
        triples: List[Triple],
        use_llm: bool = True,
        use_vector: bool = True,
    ) -> Dict[str, UUID]:
        """
        融合实体：将相似实体聚类写入 fused_entities 表
        :param triples: 原始三元组列表
        :param use_llm: 是否使用大模型进行融合决策
        :param use_vector: 是否使用向量化进行相似度计算
        :return: {原始实体名: 融合实体 UUID} 映射
        """
        logger.info("开始实体融合，输入三元组数: %d", len(triples))

        # 按类型分组提取所有实体（Triple.__post_init__ 已保证 head_type/tail_type 为 EntityType 枚举）
        entities_by_type: Dict[str, set] = {}
        for triple in triples:
            entities_by_type.setdefault(triple.head_type.value, set()).add(triple.head)
            entities_by_type.setdefault(triple.tail_type.value, set()).add(triple.tail)

        all_entities = set()
        for entities in entities_by_type.values():
            all_entities.update(entities)

        # 向量化并写入 raw_entities
        entity_vectors: Dict[str, List[float]] = {}
        if use_vector:
            entity_vectors = await self._pipeline_embed(sorted(all_entities), "实体")
            # 写入 raw_entities 表（去重）
            for etype, entities in entities_by_type.items():
                rows = [
                    {"name": e, "entity_type": etype, "vector": entity_vectors.get(e)}
                    for e in entities if e in entity_vectors
                ]
                if rows:
                    await self._db.raw_entities.insert_batch(self._pipeline_id, rows)

        # 逐类型聚类
        entity_fusion_map: Dict[str, UUID] = {}
        total_entities = sum(len(e) for e in entities_by_type.values())
        progress = ProgressLogger(total_entities, "实体融合", logger)

        for entity_type, entities in entities_by_type.items():
            entity_list = sorted(entities)
            logger.info("处理实体类型: %s, 实体数: %d", entity_type, len(entity_list))

            for entity in entity_list:
                vector = entity_vectors.get(entity)

                # ANN 搜索已有 cluster
                if use_vector and vector:
                    candidate_threshold = self._similarity_threshold * 0.6
                    candidates = await self._db.fused_entities.find_similar(
                        query_vector=vector,
                        entity_type=entity_type,
                        pipeline_id=self._pipeline_id,
                        k=5,
                        min_similarity=candidate_threshold
                    )
                else:
                    candidates = []

                # 判断：直接归入 / LLM 决策 / 新建 cluster
                best = candidates[0] if candidates else None

                if best and best["similarity"] >= self._similarity_threshold:
                    # 直接归入已有 cluster
                    fused_id = await self._db.fused_entities.upsert(
                        pipeline_id=self._pipeline_id,
                        name=best["name"],
                        entity_type=entity_type,
                        vector=vector,
                        aliases=[entity] if entity != best["name"] else [],
                        original_entities=[entity],
                    )
                    entity_fusion_map[entity] = fused_id
                    logger.debug("  实体 '%s' 归入 '%s' (相似度: %.2f)",
                                 entity, best["name"], best["similarity"])

                elif use_llm and candidates:
                    # LLM 决策
                    top_names = [c["name"] for c in candidates[:3]]
                    decision = await self._llm_entity_fusion_decision(
                        [entity] + top_names, entity_type
                    )

                    if decision.get("should_fuse"):
                        fused_name = decision["fused_name"]
                        fused_id = await self._db.fused_entities.upsert(
                            pipeline_id=self._pipeline_id,
                            name=fused_name,
                            entity_type=entity_type,
                            vector=vector,
                            aliases=[entity] if entity != fused_name else [],
                            original_entities=[entity],
                        )
                        entity_fusion_map[entity] = fused_id
                        logger.info("  实体 '%s' 融合为 '%s' (LLM 决策)", entity, fused_name)
                    else:
                        fused_id = await self._create_entity_cluster(
                            entity, entity_type, vector
                        )
                        entity_fusion_map[entity] = fused_id
                        logger.info("  实体 '%s' 创建独立堆 (LLM 不融合)", entity)
                else:
                    # 无候选，新建 cluster
                    fused_id = await self._create_entity_cluster(
                        entity, entity_type, vector
                    )
                    entity_fusion_map[entity] = fused_id
                    logger.info("  实体 '%s' 创建独立堆", entity)

                progress.update(increment=1, message=f"{entity_type}: {entity}")

        fused_count = await self._db.fused_entities.count(self._pipeline_id)
        logger.info("实体融合完成，融合实体数: %d", fused_count)
        return entity_fusion_map

    async def _create_entity_cluster(
        self, name: str, entity_type: str, vector: list
    ) -> UUID:
        """创建新的实体 cluster"""
        return await self._db.fused_entities.upsert(
            pipeline_id=self._pipeline_id,
            name=name,
            entity_type=entity_type,
            vector=vector,
            aliases=[],
            original_entities=[name],
        )

    # ================================================================
    # 关系融合
    # ================================================================

    async def fuse_relations(
        self,
        triples: List[Triple],
        use_llm: bool = True,
        use_vector: bool = True,
        reference_relations: Optional[List[str]] = None
    ) -> Dict[str, UUID]:
        """
        融合关系：将相似关系聚类写入 fused_relations 表
        :param triples: 三元组列表（实体融合后的）
        :param use_llm: 是否使用大模型进行融合决策
        :param use_vector: 是否使用向量化进行相似度计算
        :param reference_relations: 参考关系词汇表
        :return: {原始关系名: 融合关系 UUID} 映射
        """
        logger.info("开始关系融合，输入三元组数: %d", len(triples))

        relations = sorted(set(triple.relation for triple in triples))

        # 向量化并写入 raw_relations
        relation_vectors: Dict[str, List[float]] = {}
        if use_vector:
            relation_vectors = await self._pipeline_embed(relations, "关系")
            rows = [
                {"name": r, "vector": relation_vectors.get(r)}
                for r in relations if r in relation_vectors
            ]
            if rows:
                await self._db.raw_relations.insert_batch(self._pipeline_id, rows)

        # 逐个关系聚类
        relation_fusion_map: Dict[str, UUID] = {}
        progress = ProgressLogger(len(relations), "关系融合", logger)

        for relation in relations:
            vector = relation_vectors.get(relation)

            # ANN 搜索已有 cluster
            if use_vector and vector:
                candidate_threshold = self._similarity_threshold * 0.6
                candidates = await self._db.fused_relations.find_similar(
                    query_vector=vector,
                    pipeline_id=self._pipeline_id,
                    k=5,
                    min_similarity=candidate_threshold
                )
            else:
                candidates = []

            best = candidates[0] if candidates else None

            if best and best["similarity"] >= self._similarity_threshold:
                fused_id = await self._db.fused_relations.upsert(
                    pipeline_id=self._pipeline_id,
                    name=best["name"],
                    vector=vector,
                    aliases=[relation] if relation != best["name"] else [],
                    original_relations=[relation],
                )
                relation_fusion_map[relation] = fused_id
                logger.debug("  关系 '%s' 归入 '%s' (相似度: %.2f)",
                             relation, best["name"], best["similarity"])

            elif use_llm and candidates:
                top_names = [c["name"] for c in candidates[:3]]
                decision = await self._llm_relation_fusion_decision(
                    [relation] + top_names, reference_relations
                )

                if decision.get("should_fuse"):
                    fused_name = decision["fused_relation"]
                    fused_id = await self._db.fused_relations.upsert(
                        pipeline_id=self._pipeline_id,
                        name=fused_name,
                        vector=vector,
                        aliases=[relation] if relation != fused_name else [],
                        original_relations=[relation],
                    )
                    relation_fusion_map[relation] = fused_id
                    logger.info("  关系 '%s' 融合为 '%s' (LLM 决策)", relation, fused_name)
                else:
                    fused_id = await self._db.fused_relations.upsert(
                        pipeline_id=self._pipeline_id,
                        name=relation,
                        vector=vector,
                        aliases=[],
                        original_relations=[relation],
                    )
                    relation_fusion_map[relation] = fused_id
                    logger.info("  关系 '%s' 创建独立堆 (LLM 不融合)", relation)
            else:
                fused_id = await self._db.fused_relations.upsert(
                    pipeline_id=self._pipeline_id,
                    name=relation,
                    vector=vector,
                    aliases=[],
                    original_relations=[relation],
                )
                relation_fusion_map[relation] = fused_id
                logger.info("  关系 '%s' 创建独立堆", relation)

            progress.update(increment=1, message=relation)

        fused_count = await self._db.fused_relations.count(self._pipeline_id)
        logger.info("关系融合完成，融合关系数: %d", fused_count)
        return relation_fusion_map

    # ================================================================
    # 融合三元组生成
    # ================================================================

    async def build_fused_triples(
        self,
        triples: List[Triple],
        entity_map: Dict[str, UUID],
        relation_map: Dict[str, UUID],
        raw_triple_ids: List[UUID] = None,
        batch_id: str = None,
    ) -> int:
        """
        根据融合映射生成 fused_triples 并写入数据库
        :param triples: 原始三元组列表
        :param entity_map: {实体名: fused_entity UUID}
        :param relation_map: {关系名: fused_relation UUID}
        :param raw_triple_ids: 对应的 raw_triple UUID 列表（可选）
        :param batch_id: 批次 ID（增量追加时用于标记本批次数据）
        :return: 写入的融合三元组数
        """
        rows = []
        for i, triple in enumerate(triples):
            head_id = entity_map.get(triple.head)
            tail_id = entity_map.get(triple.tail)
            rel_id = relation_map.get(triple.relation)

            if not head_id or not tail_id or not rel_id:
                logger.warning(
                    "三元组缺少融合映射，跳过: (%s, %s, %s)",
                    triple.head, triple.relation, triple.tail
                )
                continue

            row = {
                "head_entity_id": head_id,
                "tail_entity_id": tail_id,
                "relation_id": rel_id,
                "confidence": triple.confidence,
            }
            if raw_triple_ids and i < len(raw_triple_ids):
                row["raw_triple_id"] = raw_triple_ids[i]
            if batch_id:
                row["batch_id"] = batch_id

            rows.append(row)

        if rows:
            await self._db.fused_triples.insert_batch(self._pipeline_id, rows)

        logger.info("融合三元组写入完成: %d 条", len(rows))
        return len(rows)

    # ================================================================
    # LLM 决策（保留原有逻辑）
    # ================================================================

    async def _llm_entity_fusion_decision(
        self,
        entities: List[str],
        entity_type: str
    ) -> Dict[str, Any]:
        """使用大模型做出实体融合决策"""
        chain = self._prompt_manager.build_json_chain("entity_fusion", self._llm.llm)

        payload = {"entity_type": entity_type, "entity_list": ", ".join(entities)}

        results = await self._llm.schedule_batch([lambda p=payload: chain.ainvoke(p)])
        decision = results[0]

        if isinstance(decision, FailedRequest):
            logger.warning("实体融合决策失败（%d 次重试），保守不融合: %s",
                           decision.attempts, decision.error)
            return {"should_fuse": False}

        return decision if isinstance(decision, dict) else {}

    async def _llm_relation_fusion_decision(
        self,
        relations: List[str],
        reference_relations: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """使用大模型做出关系融合决策"""
        sys_prompt = self._prompt_manager.get_system_prompt("relation_fusion")
        template = self._prompt_manager.get_template("relation_fusion")
        params = self._prompt_manager.get_parameters("relation_fusion")

        user_content = template.format(relation_list=", ".join(relations))

        if reference_relations:
            user_content += (
                f"\n\n## 参考关系词汇表\n\n"
                f"合并后的关系名称应尽量与以下词汇保持一致：\n\n"
                f"{', '.join(reference_relations)}"
            )

        messages = [SystemMessage(sys_prompt), HumanMessage(user_content)]
        bound_llm = self._llm.llm.bind(
            temperature=params.get("temperature", 0.3),
            max_tokens=params.get("max_tokens", 500)
        )

        async def _invoke():
            response = await bound_llm.ainvoke(messages)
            return JsonOutputParser().parse(response.content)

        results = await self._llm.schedule_batch([_invoke])
        decision = results[0]

        if isinstance(decision, FailedRequest):
            logger.warning("关系融合决策失败（%d 次重试），保守不融合: %s",
                           decision.attempts, decision.error)
            return {"should_fuse": False}

        return decision if isinstance(decision, dict) else {}

    # ================================================================
    # 向量化流水线
    # ================================================================

    async def _pipeline_embed(
        self,
        items: List[str],
        label: str,
        batch_size: int = 50
    ) -> Dict[str, List[float]]:
        """
        流水线向量化：一次性提交所有批次到调度器并发执行。
        :param items: 待向量化的文本列表
        :param label: 日志标签
        :param batch_size: 每个原子请求包含的文本数量
        :return: {文本: 向量} 字典
        """
        batches = [items[i:i + batch_size] for i in range(0, len(items), batch_size)]
        logger.info("开始预计算 %s 向量，共 %d 个，%d 个批次并发提交",
                    label, len(items), len(batches))

        task_fns = [lambda b=batch: self._vec.embed_batch(b) for batch in batches]
        results = await self._vec.schedule_batch(task_fns, priority=1)

        vectors: Dict[str, List[float]] = {}
        for batch_idx, result in enumerate(results):
            if isinstance(result, FailedRequest):
                raise RuntimeError(
                    f"{label}向量化批次 {batch_idx} 失败"
                    f"（{result.attempts} 次重试）: {result.error}"
                )
            for item, vec in zip(batches[batch_idx], result):
                vectors[item] = vec

        logger.info("%s 向量化完成，共 %d 个", label, len(vectors))
        return vectors
