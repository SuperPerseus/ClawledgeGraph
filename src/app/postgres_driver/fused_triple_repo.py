"""fused_triples 表操作（含 JOIN 查询）"""

import logging
from typing import List
from uuid import UUID

from .base_repo import BaseRepo

logger = logging.getLogger(__name__)


class FusedTripleRepo(BaseRepo):
    """融合三元组表操作，扩展 JOIN 查询"""

    TABLE = "fused_triples"
    CONFLICT_COLUMNS = (
        "raw_triple_id", "head_entity_id", "tail_entity_id",
        "relation_id", "pipeline_id"
    )

    # raw_triple_id 为 NULL 时 UNIQUE 约束失效，需用 partial index 去重
    _NULL_CONFLICT_COLS = (
        "head_entity_id", "tail_entity_id", "relation_id", "pipeline_id"
    )

    async def insert_batch(self, pipeline_id: str, rows: List[dict]) -> List[UUID]:
        """
        批量去重写入，区分 raw_triple_id 是否为 NULL 使用不同冲突目标。
        - 有 raw_triple_id：走原 UNIQUE 约束
        - 无 raw_triple_id：走 partial unique index (idx_fused_triples_dedup_null)
        """
        if not rows:
            return []

        for row in rows:
            row["pipeline_id"] = pipeline_id

        result_ids: List[UUID] = [None] * len(rows)

        async with self._pool.acquire() as conn:
            async with conn.transaction():
                for i, row in enumerate(rows):
                    has_raw = row.get("raw_triple_id") is not None

                    if has_raw:
                        cols = list(row.keys())
                        ph = [f"${j+1}" for j in range(len(cols))]
                        sql = (
                            f"INSERT INTO {self.TABLE} ({', '.join(cols)}) "
                            f"VALUES ({', '.join(ph)}) "
                            f"ON CONFLICT ({', '.join(self.CONFLICT_COLUMNS)}) "
                            f"DO NOTHING RETURNING id"
                        )
                        vals = [row[c] for c in cols]
                        row_id = await conn.fetchval(sql, *vals)
                        if row_id is None:
                            row_id = await self._select_existing_id(conn, row)
                    else:
                        # 排除 raw_triple_id 键（NULL 值不参与冲突检测）
                        cols = [c for c in row.keys() if c != "raw_triple_id"]
                        ph = [f"${j+1}" for j in range(len(cols))]
                        sql = (
                            f"INSERT INTO {self.TABLE} ({', '.join(cols)}) "
                            f"VALUES ({', '.join(ph)}) "
                            f"ON CONFLICT ({', '.join(self._NULL_CONFLICT_COLS)}) "
                            f"WHERE raw_triple_id IS NULL "
                            f"DO NOTHING RETURNING id"
                        )
                        vals = [row[c] for c in cols]
                        row_id = await conn.fetchval(sql, *vals)
                        if row_id is None:
                            where = " AND ".join(
                                f"{c} = ${j+1}" for j, c in enumerate(self._NULL_CONFLICT_COLS)
                            )
                            sel_sql = (
                                f"SELECT id FROM {self.TABLE} "
                                f"WHERE {where} AND raw_triple_id IS NULL LIMIT 1"
                            )
                            sel_vals = [row[c] for c in self._NULL_CONFLICT_COLS]
                            row_id = await conn.fetchval(sel_sql, *sel_vals)

                    result_ids[i] = row_id

        return result_ids

    async def load_full(self, pipeline_id: str, batch_id: str = None) -> List[dict]:
        """
        JOIN 查询完整的融合三元组信息（实体名/类型/关系名/来源文本）
        :param pipeline_id: 流水线 ID
        :param batch_id: 可选，按批次过滤（用于增量导入 Neo4j）
        :return: 完整三元组字典列表
        """
        conditions = ["ft.pipeline_id = $1"]
        params = [pipeline_id]

        if batch_id is not None:
            conditions.append("ft.batch_id = $2")
            params.append(batch_id)

        where_clause = " AND ".join(conditions)
        sql = f"""
            SELECT
                ft.id,
                ft.confidence,
                he.name   AS head,
                he.entity_type AS head_type,
                te.name   AS tail,
                te.entity_type AS tail_type,
                fr.name   AS relation,
                rt.id     AS raw_triple_id,
                st.content AS source
            FROM fused_triples ft
            JOIN fused_entities  he ON ft.head_entity_id = he.id
            JOIN fused_entities  te ON ft.tail_entity_id = te.id
            JOIN fused_relations fr ON ft.relation_id    = fr.id
            LEFT JOIN raw_triples rt ON ft.raw_triple_id = rt.id
            LEFT JOIN source_texts st ON rt.source_id    = st.id
            WHERE {where_clause}
            ORDER BY ft.created_at
        """
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(sql, *params)
            return [
                {
                    "id": row["id"],
                    "head": row["head"],
                    "head_type": row["head_type"],
                    "relation": row["relation"],
                    "tail": row["tail"],
                    "tail_type": row["tail_type"],
                    "confidence": row["confidence"],
                    "source": row["source"],
                    "raw_triple_id": row["raw_triple_id"],
                }
                for row in rows
            ]

    async def count_by_entity(self, entity_id: UUID) -> int:
        """统计引用某个融合实体的三元组数量"""
        sql = (
            f"SELECT COUNT(*) FROM {self.TABLE} "
            f"WHERE head_entity_id = $1 OR tail_entity_id = $1"
        )
        async with self._pool.acquire() as conn:
            return await conn.fetchval(sql, entity_id)
