"""融合三元组导入 Neo4j（仅依赖 PostgresController + Neo4jController）"""

import logging
from typing import List

from ..postgres_driver import PostgresController
from ..utils import ProgressLogger

from .neo4j_controller import Neo4jController

logger = logging.getLogger(__name__)

# 批量写入大小
_BATCH_SIZE = 200


class GraphImporter:
    """从 PostgreSQL 读取融合三元组，写入 Neo4j 图数据库"""

    def __init__(self, pg: PostgresController, neo4j: Neo4jController):
        """
        :param pg: PostgreSQL 控制器（用于读取融合三元组）
        :param neo4j: Neo4j 控制器（用于写入图数据）
        """
        self._pg = pg
        self._neo4j = neo4j

    async def import_pipeline(self, pipeline_id: str) -> int:
        """
        将指定流水线的融合三元组导入 Neo4j。
        :param pipeline_id: 流水线 ID
        :return: 导入的三元组数量
        """
        triples = await self._pg.fused_triples.load_full(pipeline_id)
        return await self._do_import(triples, pipeline_id)

    async def import_batch(self, pipeline_id: str, batch_id: str) -> int:
        """
        增量导入：仅将指定批次的融合三元组导入 Neo4j（MERGE 幂等）。
        :param pipeline_id: 流水线 ID
        :param batch_id: 批次 ID
        :return: 导入的三元组数量
        """
        triples = await self._pg.fused_triples.load_full(pipeline_id, batch_id=batch_id)
        return await self._do_import(triples, pipeline_id)

    async def reimport_pipeline(self, pipeline_id: str) -> int:
        """
        全量重导：先删除 Neo4j 中该 pipeline 的全部节点和关系，
        再从 Postgres 重新导入全部融合三元组。
        用于增量追加失败恢复后重建 Neo4j 一致性。
        :param pipeline_id: 流水线 ID
        :return: 导入的三元组数量
        """
        # 1. 清除 Neo4j 中该 pipeline 的全部数据
        async with self._neo4j.session() as session:
            await session.run(
                "MATCH (n:Entity {pipeline_id: $pid}) DETACH DELETE n",
                pid=pipeline_id,
            )
        logger.info("Neo4j 全量重导: 已清除 pipeline %s 的全部节点", pipeline_id)

        # 2. 从 Postgres 重新加载并导入
        triples = await self._pg.fused_triples.load_full(pipeline_id)
        if not triples:
            logger.info("Neo4j 全量重导: pipeline %s 无融合三元组", pipeline_id)
            return 0
        return await self._do_import(triples, pipeline_id)

    async def _do_import(self, triples: List[dict], pipeline_id: str) -> int:
        """
        内部方法：将三元组列表导入 Neo4j。
        :param triples: 融合三元组字典列表
        :param pipeline_id: 流水线 ID
        :return: 导入的三元组数量
        """
        if not triples:
            logger.warning("流水线 %s 无融合三元组，跳过导入", pipeline_id)
            return 0

        logger.info("从 PostgreSQL 加载 %d 条融合三元组，开始导入 Neo4j", len(triples))

        # 2. 收集去重节点
        nodes = {}  # key: (name, entity_type) -> dict
        for t in triples:
            for name, etype in [(t["head"], t["head_type"]), (t["tail"], t["tail_type"])]:
                key = (name, etype)
                if key not in nodes:
                    nodes[key] = {"name": name, "entity_type": etype, "pipeline_id": pipeline_id}

        # 3. 创建索引（幂等）
        await self._ensure_index()

        # 4. 批量写入节点
        node_list = list(nodes.values())
        await self._batch_merge_nodes(node_list)

        # 5. 批量写入关系
        await self._batch_merge_relations(triples, pipeline_id)

        logger.info("Neo4j 导入完成: %d 个节点, %d 条关系", len(node_list), len(triples))
        return len(triples)

    async def _ensure_index(self):
        """创建 Entity 节点的复合索引（幂等）"""
        cypher = (
            "CREATE INDEX entity_lookup IF NOT EXISTS "
            "FOR (n:Entity) ON (n.name, n.entity_type, n.pipeline_id)"
        )
        async with self._neo4j.session() as session:
            await session.run(cypher)
        logger.info("Neo4j 索引已就绪")

    async def _batch_merge_nodes(self, node_list: List[dict]):
        """批量 MERGE 节点"""
        cypher = (
            "UNWIND $rows AS row "
            "MERGE (n:Entity {name: row.name, entity_type: row.entity_type, pipeline_id: row.pipeline_id})"
        )
        progress = ProgressLogger(len(node_list), "节点写入", logger)

        for i in range(0, len(node_list), _BATCH_SIZE):
            batch = node_list[i:i + _BATCH_SIZE]
            async with self._neo4j.session() as session:
                await session.run(cypher, rows=batch)
            progress.update(len(batch))

    async def _batch_merge_relations(self, triples: List[dict], pipeline_id: str):
        """批量 MERGE 关系"""
        cypher = (
            "UNWIND $rows AS row "
            "MATCH (h:Entity {name: row.head, entity_type: row.head_type, pipeline_id: row.pid}) "
            "MATCH (t:Entity {name: row.tail, entity_type: row.tail_type, pipeline_id: row.pid}) "
            "MERGE (h)-[r:REL {name: row.relation, pipeline_id: row.pid}]->(t) "
            "SET r.confidence = row.confidence, r.source = row.source"
        )
        progress = ProgressLogger(len(triples), "关系写入", logger)

        for i in range(0, len(triples), _BATCH_SIZE):
            batch_raw = triples[i:i + _BATCH_SIZE]
            rows = [
                {
                    "head": t["head"],
                    "head_type": t["head_type"],
                    "tail": t["tail"],
                    "tail_type": t["tail_type"],
                    "relation": t["relation"],
                    "confidence": t["confidence"],
                    "source": t["source"],
                    "pid": pipeline_id,
                }
                for t in batch_raw
            ]
            async with self._neo4j.session() as session:
                await session.run(cypher, rows=rows)
            progress.update(len(batch_raw))
