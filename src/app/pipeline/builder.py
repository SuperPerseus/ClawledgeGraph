"""流水线构建器：封装 7 步知识图谱构建流程，供 HTTP API 调用

支持两种模式：
- build_pipeline: 首次构建（创建新知识库）
- append_to_pipeline: 增量追加（向已有知识库追加新文件）
"""

import hashlib
import logging
import tempfile
import os
from datetime import datetime, timezone
from pathlib import Path

from ..llm import LLMController
from ..knowledge import TripleExtractor, RelationDiscoverer, KnowledgeFusion, VectorController
from ..postgres_driver import PostgresController
from ..neo4j_driver import Neo4jController, GraphImporter
from ..adapters import CsvAdapter, TxtAdapter, JsonAdapter, TtlAdapter


_EXTRA_LOG_NAMESPACES = [
    "app.knowledge",
    "app.neo4j_driver",
]


def _make_file_handler(log_file: Path) -> logging.FileHandler:
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(logging.Formatter(
        "%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    return fh


def _make_file_logger(
    name: str, log_file: Path
) -> tuple[logging.Logger, logging.FileHandler]:
    """为指定 pipeline/batch 创建独立文件日志记录器，并返回 handler 供挂载到其他 logger"""
    fh = _make_file_handler(log_file)
    pipeline_logger = logging.getLogger(f"pipeline.{name}")
    pipeline_logger.setLevel(logging.DEBUG)
    pipeline_logger.addHandler(fh)
    return pipeline_logger, fh


def _compute_content_hash(source_type: str, content: str) -> str:
    """计算内容的 SHA-256 哈希"""
    if source_type == "text":
        raw = content.encode("utf-8")
    else:
        # 文件路径：读取文件内容
        try:
            raw = Path(content).read_bytes()
        except Exception:
            raw = content.encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# ================================================================
# 步骤 1-6 通用批次执行（提炼自原 build_pipeline）
# ================================================================

async def _run_batch(
    pipeline_id: str,
    batch_id: str,
    source_type: str,
    content: str,
    db: PostgresController,
    llm: LLMController,
    vec: VectorController,
    logger: logging.Logger,
) -> dict:
    """
    执行步骤 1-6 的三元组提取与融合流程（不含 Neo4j 导入）。
    所有写入操作都注入 batch_id，便于按批次回滚。

    :param pipeline_id: 流水线 ID
    :param batch_id: 当前批次 ID
    :param source_type: 数据源类型
    :param content: 文件路径或原始文本
    :param db: PostgresController
    :param llm: LLMController
    :param vec: VectorController
    :param logger: 日志记录器
    :return: 统计信息字典
    """
    similarity_threshold = float(os.getenv("SIMILARITY_THRESHOLD", 0.8))
    tmp_path = None

    try:
        # 步骤 1：读取数据源
        logger.info("--- 步骤1: 读取数据源 ---")
        norm = source_type.lower()
        if norm == "text":
            tmp_path = Path(tempfile.mktemp(suffix=".txt"))
            tmp_path.write_text(content, encoding="utf-8")
            adapter = TxtAdapter(str(tmp_path))
        elif norm in ("file", "csv"):
            adapter = CsvAdapter(content)
        elif norm == "txt":
            adapter = TxtAdapter(content)
        elif norm == "json":
            adapter = JsonAdapter(content)
        elif norm == "ttl":
            adapter = TtlAdapter(content)
        else:
            raise ValueError(f"不支持的数据源类型: {source_type}")

        sentences = adapter.read()
        logger.info("成功读取 %d 个句子", len(sentences))

        # 步骤 2：三元组提取
        logger.info("--- 步骤2: 三元组提取 ---")
        extractor = TripleExtractor(llm)
        extraction_result = await extractor.extract_from_sentences(sentences)
        logger.info("提取到 %d 个原始三元组", extraction_result.total_count)

        unique_sources = list(set(t.source for t in extraction_result.triples if t.source))
        source_rows = [{"content": s, "batch_id": batch_id} for s in unique_sources]
        source_ids = await db.source_texts.insert_batch(pipeline_id, source_rows)
        source_id_map = dict(zip(unique_sources, source_ids))

        raw_triple_rows = [
            {
                "head": t.head,
                "head_type": t.head_type.value,
                "relation": t.relation,
                "tail": t.tail,
                "tail_type": t.tail_type.value,
                "confidence": t.confidence,
                "source_id": source_id_map.get(t.source) if t.source else None,
                "batch_id": batch_id,
            }
            for t in extraction_result.triples
        ]
        raw_triple_ids = await db.raw_triples.insert_batch(pipeline_id, raw_triple_rows)
        logger.info("原始三元组已写入数据库: %d 条", len(raw_triple_ids))

        # 步骤 3：关系发现
        logger.info("--- 步骤3: 关系发现 ---")
        discoverer = RelationDiscoverer(llm)
        discovery_result = await discoverer.discover_from_sentences(sentences)
        logger.info("发现 %d 个原始关系", discovery_result.total_count)

        # 记录融合前计数（用于增量统计）
        pre_entity_count = await db.fused_entities.count(pipeline_id)
        pre_relation_count = await db.fused_relations.count(pipeline_id)
        pre_triple_count = await db.fused_triples.count(pipeline_id)

        # 步骤 4：实体融合
        logger.info("--- 步骤4: 实体融合 ---")
        fusion = KnowledgeFusion(llm, vec, db, pipeline_id, similarity_threshold=similarity_threshold)
        entity_map = await fusion.fuse_entities(extraction_result.triples, use_llm=True, use_vector=True)
        fused_entity_count = await db.fused_entities.count(pipeline_id)
        entity_delta = fused_entity_count - pre_entity_count
        logger.info("融合后实体数: %d (本次新增: %d)", fused_entity_count, entity_delta)

        # 步骤 5：关系融合
        logger.info("--- 步骤5: 关系融合 ---")
        relation_map = await fusion.fuse_relations(
            extraction_result.triples,
            use_llm=True,
            use_vector=True,
            reference_relations=discovery_result.unique_relations,
        )
        fused_relation_count = await db.fused_relations.count(pipeline_id)
        relation_delta = fused_relation_count - pre_relation_count
        logger.info("融合后关系数: %d (本次新增: %d)", fused_relation_count, relation_delta)

        # 步骤 6：生成融合三元组
        logger.info("--- 步骤6: 生成融合三元组 ---")
        fused_count = await fusion.build_fused_triples(
            extraction_result.triples, entity_map, relation_map,
            raw_triple_ids=raw_triple_ids, batch_id=batch_id,
        )
        fused_triple_count = await db.fused_triples.count(pipeline_id)
        triple_delta = fused_triple_count - pre_triple_count
        logger.info("融合三元组数: %d (本次新增: %d)", fused_triple_count, triple_delta)

        return {
            "raw_count": extraction_result.total_count,
            "fused_entity_count": fused_entity_count,
            "fused_entity_delta": entity_delta,
            "fused_relation_count": fused_relation_count,
            "fused_relation_delta": relation_delta,
            "fused_triple_count": fused_triple_count,
            "fused_triple_delta": triple_delta,
        }

    finally:
        if tmp_path and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


# ================================================================
# 首次构建（保留原有语义，内部调用 _run_batch）
# ================================================================

async def build_pipeline(
    pipeline_id: str,
    source_type: str,
    content: str,
    alias: str | None,
    db: PostgresController,
    llm: LLMController,
    vec: VectorController,
    neo4j: Neo4jController,
    log_file: Path,
    source_name: str | None = None,
) -> None:
    """
    执行完整的 7 步知识图谱构建流程（首次构建）。

    :param pipeline_id: 已在数据库中预注册的流水线 ID
    :param source_type: "file" | "text" | "csv" | "json"
    :param content: source_type="file"/"csv"/"json" 时为文件绝对路径；"text" 时为原始文本
    :param alias: 流水线别名
    :param db: 已连接的 PostgresController
    :param llm: 已连接的 LLMController
    :param vec: 已连接的 VectorController
    :param neo4j: 已连接的 Neo4jController
    :param log_file: 日志写入路径
    """
    # 首次构建的 batch_id 就是 pipeline_id 本身
    batch_id = pipeline_id

    # 确保日志目录结构：logs/{pipeline_id}/
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logger, file_handler = _make_file_logger(pipeline_id, log_file)
    extra_loggers = [logging.getLogger(ns) for ns in _EXTRA_LOG_NAMESPACES]
    for el in extra_loggers:
        el.addHandler(file_handler)
    _failed = False

    try:
        logger.info("=" * 60)
        logger.info("开始知识图谱构建流程")
        logger.info("流水线 ID: %s | 别名: %s", pipeline_id, alias or "(无)")
        logger.info("=" * 60)

        # 写入"运行中"的文件记录，让前端能实时看到批次
        content_hash = _compute_content_hash(source_type, content)
        _source_name = source_name or ("(文本输入)" if source_type == "text" else Path(content).name)
        await db.pipelines.append_file_record(pipeline_id, {
            "batch_id": batch_id,
            "content_hash": content_hash,
            "source_type": source_type,
            "source_name": _source_name,
            "status": "running",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })

        # 步骤 1-6
        stats = await _run_batch(
            pipeline_id=pipeline_id,
            batch_id=batch_id,
            source_type=source_type,
            content=content,
            db=db,
            llm=llm,
            vec=vec,
            logger=logger,
        )

        # 步骤 7：导入 Neo4j
        logger.info("--- 步骤7: 导入 Neo4j ---")
        importer = GraphImporter(db, neo4j)
        imported_count = await importer.import_pipeline(pipeline_id)
        logger.info("已导入 %d 条三元组到 Neo4j", imported_count)

        # 更新文件记录状态为完成
        await db.pipelines.update_file_status(pipeline_id, batch_id, "done")

        await db.pipelines.update_status(pipeline_id, "completed")
        # 设置 batch_count = 1
        async with db._blocking_pool.acquire() as conn:
            await conn.execute(
                "UPDATE pipeline_metadata SET batch_count = 1 WHERE pipeline_id = $1",
                pipeline_id,
            )

        logger.info("=" * 60)
        logger.info("知识图谱构建流程完成！")
        logger.info(
            "统计：原始三元组=%d, 融合实体=%d, 融合关系=%d, 融合三元组=%d, Neo4j导入=%d",
            stats["raw_count"], stats["fused_entity_count"],
            stats["fused_relation_count"], stats["fused_triple_count"], imported_count,
        )
        logger.info("=" * 60)

    except Exception as e:
        logger.error("流水线构建失败: %s", str(e), exc_info=True)
        _failed = True
        # 清理 Neo4j 已写入的部分数据
        try:
            async with neo4j.session() as session:
                await session.run(
                    "MATCH (n:Entity {pipeline_id: $pid}) DETACH DELETE n",
                    pid=pipeline_id,
                )
        except Exception:
            pass
        # 按 FK 顺序清理 Postgres 已写入的部分数据（含 pipeline_metadata 记录本身）
        for repo in (
            db.fused_triples, db.fused_entities, db.fused_relations,
            db.raw_triples, db.source_texts, db.raw_entities, db.raw_relations,
            db.pipelines,
        ):
            try:
                await repo.delete_by_pipeline(pipeline_id)
            except Exception:
                pass
    finally:
        for el in extra_loggers:
            el.removeHandler(file_handler)
        pipeline_logger = logging.getLogger(f"pipeline.{pipeline_id}")
        pipeline_logger.removeHandler(file_handler)
        file_handler.close()
        # 失败时删除日志文件（句柄已释放）
        if _failed:
            log_file.unlink(missing_ok=True)


# ================================================================
# 增量追加（新增功能）
# ================================================================

async def append_to_pipeline(
    pipeline_id: str,
    batch_id: str,
    source_type: str,
    content: str,
    content_hash: str,
    db: PostgresController,
    llm: LLMController,
    vec: VectorController,
    neo4j: Neo4jController,
    log_file: Path,
    source_name: str | None = None,
) -> None:
    """
    向已有知识库增量追加文件/文本。采用"快照 + 恢复"原子设计：
    追加前备份当前融合状态，全部步骤成功后才提交，失败则从快照恢复原状。

    :param pipeline_id: 已存在的流水线 ID
    :param batch_id: 本次追加的批次 ID
    :param source_type: 数据源类型
    :param content: 文件路径或原始文本
    :param content_hash: 内容的 SHA-256 哈希
    :param db: PostgresController
    :param llm: LLMController
    :param vec: VectorController
    :param neo4j: Neo4jController
    :param log_file: 日志写入路径
    """
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logger, file_handler = _make_file_logger(f"{pipeline_id}.{batch_id}", log_file)
    extra_loggers = [logging.getLogger(ns) for ns in _EXTRA_LOG_NAMESPACES]
    for el in extra_loggers:
        el.addHandler(file_handler)

    locked = False

    try:
        logger.info("=" * 60)
        logger.info("开始增量追加流程")
        logger.info("流水线 ID: %s | 批次 ID: %s", pipeline_id, batch_id)
        logger.info("=" * 60)

        # ① 抢锁
        locked = await db.pipelines.try_lock(pipeline_id)
        if not locked:
            logger.error("流水线 %s 正忙，无法追加", pipeline_id)
            raise RuntimeError("知识库正在处理中，请稍后再试")

        # ② 快照：备份当前融合状态
        logger.info("--- 创建融合数据快照 ---")

        # 写入"运行中"的文件记录，让前端能实时看到批次
        _source_name = source_name or ("(文本输入)" if source_type == "text" else Path(content).name)
        await db.pipelines.append_file_record(pipeline_id, {
            "batch_id": batch_id,
            "content_hash": content_hash,
            "source_type": source_type,
            "source_name": _source_name,
            "status": "running",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })

        snapshot_count = await db.fused_snapshots.create_snapshot(pipeline_id, batch_id)
        logger.info("快照完成: %d 行", snapshot_count)

        # ③ 执行步骤 1-6
        stats = await _run_batch(
            pipeline_id=pipeline_id,
            batch_id=batch_id,
            source_type=source_type,
            content=content,
            db=db,
            llm=llm,
            vec=vec,
            logger=logger,
        )

        # ④ 步骤 7：Neo4j 增量导入（仅本 batch）
        logger.info("--- 步骤7: 增量导入 Neo4j ---")
        importer = GraphImporter(db, neo4j)
        imported_count = await importer.import_batch(pipeline_id, batch_id)
        logger.info("已增量导入 %d 条三元组到 Neo4j", imported_count)

        # ⑤ 全部成功
        # 删除快照
        await db.fused_snapshots.delete_snapshot(batch_id)
        # 更新文件记录状态为完成
        await db.pipelines.update_file_status(pipeline_id, batch_id, "done")
        # 释放锁
        await db.pipelines.release_lock(pipeline_id, success=True)
        locked = False

        logger.info("=" * 60)
        logger.info("增量追加流程完成！")
        logger.info(
            "统计：原始三元组=%d | 融合实体: 总量%d(+%d) | 融合关系: 总量%d(+%d) "
            "| 融合三元组: 总量%d(+%d) | Neo4j增量导入=%d",
            stats["raw_count"],
            stats["fused_entity_count"], stats["fused_entity_delta"],
            stats["fused_relation_count"], stats["fused_relation_delta"],
            stats["fused_triple_count"], stats["fused_triple_delta"],
            imported_count,
        )
        logger.info("=" * 60)

    except Exception as e:
        logger.error("增量追加失败: %s", str(e), exc_info=True)

        # ⑥-⑫ 失败恢复
        logger.info("--- 开始失败恢复 ---")
        recovery_ok = False
        try:
            # 删除本 batch 的中间数据
            for repo in (
                db.fused_triples, db.raw_triples, db.source_texts,
                db.raw_entities, db.raw_relations,
            ):
                try:
                    await repo.delete_by_batch(batch_id)
                except Exception:
                    pass

            # 从快照恢复 fused_entities + fused_relations
            restored = await db.fused_snapshots.restore_snapshot(pipeline_id, batch_id)
            logger.info("从快照恢复 %d 行融合数据", restored)

            # Neo4j 全量重导
            logger.info("Neo4j 全量重导中...")
            importer = GraphImporter(db, neo4j)
            reimported = await importer.reimport_pipeline(pipeline_id)
            logger.info("Neo4j 全量重导完成: %d 条三元组", reimported)

            recovery_ok = True
            logger.info("失败恢复完成，知识库已恢复到追加前状态")
        except Exception as restore_err:
            logger.error("失败恢复过程出错: %s", str(restore_err), exc_info=True)

        # 无论恢复是否成功，都清理快照和更新文件状态
        try:
            await db.fused_snapshots.delete_snapshot(batch_id)
        except Exception:
            pass
        try:
            error_msg = str(e) if recovery_ok else f"{e} (恢复也失败)"
            await db.pipelines.update_file_status(
                pipeline_id, batch_id, "failed", error_msg=error_msg
            )
        except Exception:
            pass

        # 释放锁
        if locked:
            try:
                await db.pipelines.release_lock(pipeline_id, success=False)
            except Exception:
                pass

    finally:
        for el in extra_loggers:
            el.removeHandler(file_handler)
        batch_logger = logging.getLogger(f"pipeline.{pipeline_id}.{batch_id}")
        batch_logger.removeHandler(file_handler)
        file_handler.close()
