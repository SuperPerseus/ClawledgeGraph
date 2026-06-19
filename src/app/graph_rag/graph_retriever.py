"""图谱检索器：向量匹配实体 + Neo4j 子图扩散"""

import logging
from typing import List

from ..knowledge import VectorController
from ..postgres_driver import PostgresController
from ..neo4j_driver import Neo4jController

logger = logging.getLogger(__name__)


class GraphRetriever:
    """
    基于向量相似度匹配实体，再在 Neo4j 中做 N 跳扩散检索子图。

    流程：
    1. 向量化用户问题
    2. pgvector ANN 搜索最相似的融合实体
    3. 以匹配实体为起点，在 Neo4j 中扩散 N 跳获取相关三元组
    """

    def __init__(
        self,
        vec: VectorController,
        db: PostgresController,
        neo4j: Neo4jController,
        pipeline_id: str,
        top_k: int = 5,
        max_hops: int = 2,
        min_similarity: float = 0.45,
    ):
        """
        :param vec: 向量化控制器
        :param db: PostgreSQL 控制器（用于 ANN 搜索）
        :param neo4j: Neo4j 控制器（用于子图扩散）
        :param pipeline_id: 流水线 ID
        :param top_k: ANN 搜索返回的最相似实体数量
        :param max_hops: Neo4j 子图扩散最大跳数
        :param min_similarity: ANN 搜索最低相似度阈值，低于此值的实体被过滤
        """
        self._vec = vec
        self._db = db
        self._neo4j = neo4j
        self._pipeline_id = pipeline_id
        self._top_k = top_k
        self._max_hops = max_hops
        self._min_similarity = min_similarity

    async def retrieve(self, query: str) -> List[dict]:
        """
        检索与用户问题相关的子图三元组。
        :param query: 用户问题
        :return: 去重后的三元组列表
        """
        # 1. 向量化问题
        query_vector = await self._vec.embed(query)
        logger.info("问题向量化完成，维度: %d", len(query_vector))

        # 2. pgvector ANN 搜索最相似实体
        similar_entities = await self._db.fused_entities.find_similar(
            query_vector=query_vector,
            pipeline_id=self._pipeline_id,
            k=self._top_k,
            min_similarity=self._min_similarity,
        )

        if not similar_entities:
            logger.warning("未找到相似度 >= %.2f 的相关实体", self._min_similarity)
            return []

        entity_names = [e["name"] for e in similar_entities]
        logger.info("ANN 搜索匹配到 %d 个实体", len(entity_names))
        if logger.isEnabledFor(logging.DEBUG):
            for e in similar_entities:
                logger.debug(
                    "  - %s [%s] 相似度: %.4f  别名: %s",
                    e["name"], e["entity_type"], e["similarity"],
                    e["aliases"] or "无",
                )

        # 3. Neo4j N 跳扩散
        triples = await self._expand_subgraph(entity_names)
        logger.info("子图扩散获取 %d 条去重三元组（跳数: %d）", len(triples), self._max_hops)
        for t in triples:
            logger.debug(
                "  (%s[%s]) --[%s]--> (%s[%s])",
                t["head"], t["head_type"], t["relation"], t["tail"], t["tail_type"],
            )
        return triples

    async def _expand_subgraph(self, entity_names: List[str]) -> List[dict]:
        """
        以实体名列表为起点，在 Neo4j 中做 N 跳扩散查询。
        :param entity_names: 起始实体名列表
        :return: 去重后的三元组列表
        """
        cypher = (
            "UNWIND $names AS seed_name "
            "MATCH (start:Entity {pipeline_id: $pid}) "
            "WHERE start.name = seed_name "
            "MATCH path = (start)-[r:REL*1..$hops]-(neighbor:Entity) "
            "WITH relationships(path) AS rels, nodes(path) AS ns "
            "UNWIND range(0, size(rels)-1) AS i "
            "WITH startNode(rels[i]) AS h, rels[i] AS rel, endNode(rels[i]) AS t "
            "RETURN DISTINCT "
            "  h.name AS head, h.entity_type AS head_type, "
            "  rel.name AS relation, rel.confidence AS confidence, "
            "  t.name AS tail, t.entity_type AS tail_type"
        )

        async with self._neo4j.session() as session:
            # Neo4j 不支持参数化可变长度路径，需要拼接跳数
            actual_cypher = cypher.replace("$hops", str(self._max_hops))
            result = await session.run(
                actual_cypher,
                names=entity_names,
                pid=self._pipeline_id,
            )
            records = await result.data()

        # 去重（基于 head+relation+tail）
        seen = set()
        triples = []
        for r in records:
            key = (r["head"], r["relation"], r["tail"])
            if key not in seen:
                seen.add(key)
                triples.append({
                    "head": r["head"],
                    "head_type": r["head_type"],
                    "relation": r["relation"],
                    "tail": r["tail"],
                    "tail_type": r["tail_type"],
                    "confidence": r["confidence"],
                })

        return triples
