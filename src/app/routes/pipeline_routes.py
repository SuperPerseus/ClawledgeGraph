"""流水线管理路由：数据集列表、流水线构建触发、增量追加、图数据获取、日志查看"""

import asyncio
import logging
import os
import uuid
from pathlib import Path

from aiohttp import web

from ..pipeline import build_pipeline, append_to_pipeline, _compute_content_hash
from ..llm import LLMController
from ..knowledge import VectorController
from ..postgres_driver import PostgresController
from ..neo4j_driver import Neo4jController

logger = logging.getLogger(__name__)


class PipelineRouteHandler:
    """流水线管理路由处理器"""

    def __init__(
        self,
        db: PostgresController,
        llm: LLMController,
        vec: VectorController,
        neo4j: Neo4jController,
        dataset_dir: Path,
        logs_dir: Path,
    ):
        self._db = db
        self._llm = llm
        self._vec = vec
        self._neo4j = neo4j
        self._dataset_dir = dataset_dir
        self._logs_dir = logs_dir
        self._logs_dir.mkdir(parents=True, exist_ok=True)

    def register(self, app: web.Application):
        app.router.add_get("/api/datasets", self.handle_datasets)
        app.router.add_post("/api/pipelines/build", self.handle_build)
        app.router.add_post("/api/pipelines/{pipeline_id}/append", self.handle_append)
        app.router.add_get("/api/pipelines/{pipeline_id}/files", self.handle_files)
        app.router.add_get("/api/pipelines/{pipeline_id}/stats", self.handle_stats)
        app.router.add_get("/api/pipelines/{pipeline_id}/graph", self.handle_graph)
        app.router.add_get("/api/pipelines/{pipeline_id}/logs", self.handle_logs)
        app.router.add_delete("/api/pipelines/{pipeline_id}/logs", self.handle_delete_log)
        app.router.add_delete("/api/pipelines/{pipeline_id}", self.handle_delete)
        app.router.add_get("/api/logs", self.handle_list_logs)

    async def handle_datasets(self, request: web.Request) -> web.Response:
        """列出 dataset 目录下所有可用文件"""
        if not self._dataset_dir.exists():
            return web.json_response([])
        files = [
            f.name for f in self._dataset_dir.iterdir()
            if f.is_file() and not f.name.startswith(".")
        ]
        files.sort()
        return web.json_response(files)

    # ------------------------------------------------------------------
    # 首次构建
    # ------------------------------------------------------------------

    async def handle_build(self, request: web.Request) -> web.Response:
        """触发后台流水线构建，立即返回 pipeline_id"""
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "请求体必须为 JSON"}, status=400)

        source_type: str = body.get("source_type", "")
        if source_type not in ("file", "text", "csv", "txt", "json"):
            return web.json_response({"error": "source_type 必须为 file/text/csv/txt/json"}, status=400)

        alias: str | None = body.get("alias") or None

        if source_type == "text":
            text = body.get("text", "").strip()
            if not text:
                return web.json_response({"error": "text 不能为空"}, status=400)
            content = text
        else:
            file_name = body.get("file_name", "").strip()
            if not file_name:
                return web.json_response({"error": "file_name 不能为空"}, status=400)
            # 防止路径穿越
            file_path = (self._dataset_dir / file_name).resolve()
            if not str(file_path).startswith(str(self._dataset_dir.resolve())):
                return web.json_response({"error": "非法文件路径"}, status=400)
            if not file_path.exists():
                return web.json_response({"error": f"文件不存在: {file_name}"}, status=404)
            content = str(file_path)
            # 根据后缀推断类型（去掉开头的点后匹配）
            if source_type == "file":
                ext = file_path.suffix.lower().lstrip(".")
                source_type = ext if ext else "csv"

        pipeline_id = str(uuid.uuid4())[:8]
        # 日志路径：logs/{pipeline_id}/{pipeline_id}.log（首次构建 batch_id=pipeline_id）
        log_file = self._logs_dir / pipeline_id / f"{pipeline_id}.log"

        embedding_model = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-large")
        vector_dim = int(os.getenv("EMBEDDING_VECTOR_DIM", 2000))
        similarity_threshold = float(os.getenv("SIMILARITY_THRESHOLD", 0.8))

        await self._db.pipelines.insert_one(
            pipeline_id=pipeline_id,
            embedding_model=embedding_model,
            vector_dim=vector_dim,
            similarity_threshold=similarity_threshold,
            alias=alias,
        )

        asyncio.create_task(
            build_pipeline(
                pipeline_id=pipeline_id,
                source_type=source_type,
                content=content,
                alias=alias,
                db=self._db,
                llm=self._llm,
                vec=self._vec,
                neo4j=self._neo4j,
                log_file=log_file,
                source_name=body.get("file_name") if source_type != "text" else None,
            ),
            name=f"build-{pipeline_id}",
        )

        logger.info("已提交流水线构建任务: pipeline_id=%s alias=%s", pipeline_id, alias)
        return web.json_response({"pipeline_id": pipeline_id, "status": "running"})

    # ------------------------------------------------------------------
    # 增量追加
    # ------------------------------------------------------------------

    async def handle_append(self, request: web.Request) -> web.Response:
        """向已有知识库追加文件/文本，异步执行"""
        pipeline_id = request.match_info["pipeline_id"]

        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "请求体必须为 JSON"}, status=400)

        source_type: str = body.get("source_type", "")
        if source_type not in ("file", "text", "csv", "txt", "json"):
            return web.json_response(
                {"error": "source_type 必须为 file/text/csv/txt/json"}, status=400
            )

        # 验证 pipeline 存在
        pipeline = await self._db.pipelines.get(pipeline_id)
        if not pipeline:
            return web.json_response({"error": "知识库不存在"}, status=404)

        # 验证状态是否可追加
        status = pipeline.get("status", "")
        if status != "completed":
            return web.json_response(
                {"error": f"知识库当前状态为 '{status}'，无法追加（仅 completed 可追加）"},
                status=409,
            )

        # 解析内容
        if source_type == "text":
            text = body.get("text", "").strip()
            if not text:
                return web.json_response({"error": "text 不能为空"}, status=400)
            content = text
        else:
            file_name = body.get("file_name", "").strip()
            if not file_name:
                return web.json_response({"error": "file_name 不能为空"}, status=400)
            file_path = (self._dataset_dir / file_name).resolve()
            if not str(file_path).startswith(str(self._dataset_dir.resolve())):
                return web.json_response({"error": "非法文件路径"}, status=400)
            if not file_path.exists():
                return web.json_response(
                    {"error": f"文件不存在: {file_name}"}, status=404
                )
            content = str(file_path)
            if source_type == "file":
                ext = file_path.suffix.lower().lstrip(".")
                source_type = ext if ext else "csv"

        # 内容哈希查重
        content_hash = _compute_content_hash(source_type, content)
        if await self._db.pipelines.check_file_exists(pipeline_id, content_hash):
            return web.json_response(
                {"error": "该内容已在知识库中（重复文件）"}, status=409
            )

        # 生成 batch_id 并启动异步任务
        batch_id = str(uuid.uuid4())[:8]
        log_file = self._logs_dir / pipeline_id / f"{batch_id}.log"

        asyncio.create_task(
            append_to_pipeline(
                pipeline_id=pipeline_id,
                batch_id=batch_id,
                source_type=source_type,
                content=content,
                content_hash=content_hash,
                db=self._db,
                llm=self._llm,
                vec=self._vec,
                neo4j=self._neo4j,
                log_file=log_file,
                source_name=body.get("file_name") if source_type != "text" else None,
            ),
            name=f"append-{pipeline_id}-{batch_id}",
        )

        logger.info(
            "已提交增量追加任务: pipeline_id=%s batch_id=%s", pipeline_id, batch_id
        )
        return web.json_response({
            "pipeline_id": pipeline_id,
            "batch_id": batch_id,
            "status": "appending",
        })

    # ------------------------------------------------------------------
    # 文件列表
    # ------------------------------------------------------------------

    async def handle_files(self, request: web.Request) -> web.Response:
        """获取指定知识库的文件列表"""
        pipeline_id = request.match_info["pipeline_id"]
        try:
            files = await self._db.pipelines.get_files(pipeline_id)
        except Exception as e:
            logger.error("获取文件列表失败: %s", str(e))
            return web.json_response({"error": "获取文件列表失败"}, status=500)
        return web.json_response({"files": files})

    # ------------------------------------------------------------------
    # 统计信息
    # ------------------------------------------------------------------

    async def handle_stats(self, request: web.Request) -> web.Response:
        """获取指定知识库的统计信息（实体数、关系数、三元组数）"""
        pipeline_id = request.match_info["pipeline_id"]
        try:
            async with self._db._blocking_pool.acquire() as conn:
                entity_count = await conn.fetchval(
                    "SELECT COUNT(*) FROM fused_entities WHERE pipeline_id = $1",
                    pipeline_id,
                )
                relation_count = await conn.fetchval(
                    "SELECT COUNT(*) FROM fused_relations WHERE pipeline_id = $1",
                    pipeline_id,
                )
                triple_count = await conn.fetchval(
                    "SELECT COUNT(*) FROM fused_triples WHERE pipeline_id = $1",
                    pipeline_id,
                )
            return web.json_response({
                "entity_count": entity_count or 0,
                "relation_count": relation_count or 0,
                "triple_count": triple_count or 0,
            })
        except Exception as e:
            logger.error("获取统计信息失败: %s", str(e))
            return web.json_response({"error": "获取统计信息失败"}, status=500)

    # ------------------------------------------------------------------
    # 图数据
    # ------------------------------------------------------------------

    async def handle_graph(self, request: web.Request) -> web.Response:
        """从 Neo4j 查询指定流水线的图数据，返回 {nodes, edges}"""
        pipeline_id = request.match_info["pipeline_id"]

        try:
            async with self._neo4j.session() as session:
                result = await session.run(
                    """
                    MATCH (a:Entity)-[r]->(b:Entity)
                    WHERE a.pipeline_id = $pid AND b.pipeline_id = $pid
                    RETURN
                        a.name AS head, a.entity_type AS head_type,
                        r.name AS rel,
                        r.confidence AS confidence,
                        b.name AS tail, b.entity_type AS tail_type
                    """,
                    pid=pipeline_id,
                )
                records = await result.data()
        except Exception as e:
            logger.error("查询 Neo4j 图数据失败: %s", str(e))
            return web.json_response({"error": "图数据库查询失败"}, status=500)

        node_map: dict[str, dict] = {}
        edges: list[dict] = []

        for i, rec in enumerate(records):
            for name_key, type_key in (("head", "head_type"), ("tail", "tail_type")):
                name = rec[name_key]
                if name not in node_map:
                    node_map[name] = {
                        "id": name,
                        "label": name,
                        "entity_type": rec[type_key] or "Concept",
                    }
            edges.append({
                "id": f"e{i}",
                "source": rec["head"],
                "target": rec["tail"],
                "label": rec["rel"],
                "confidence": float(rec["confidence"] or 0),
            })

        return web.json_response({"nodes": list(node_map.values()), "edges": edges})

    # ------------------------------------------------------------------
    # 日志（适配 logs/{pid}/{batch_id}.log 目录结构）
    # ------------------------------------------------------------------

    async def handle_list_logs(self, request: web.Request) -> web.Response:
        """返回当前有日志文件的流水线 ID 列表"""
        if not self._logs_dir.exists():
            return web.json_response({"pipeline_ids": []})

        ids = set()
        for item in self._logs_dir.iterdir():
            if item.is_dir():
                # 新结构：logs/{pid}/ 目录
                ids.add(item.name)
            elif item.suffix == ".log" and item.is_file():
                # 兼容旧结构：logs/{pid}.log
                ids.add(item.stem)

        return web.json_response({"pipeline_ids": sorted(ids)})

    async def handle_logs(self, request: web.Request) -> web.Response:
        """返回指定流水线的构建日志文本

        查询参数:
        - batch_id: 可选，指定返回特定批次的日志；不传则拼接所有批次日志
        """
        pipeline_id = request.match_info["pipeline_id"]
        batch_id = request.query.get("batch_id")

        log_dir = self._logs_dir / pipeline_id

        if batch_id:
            # 返回特定批次日志
            log_file = log_dir / f"{batch_id}.log"
            if not log_file.exists():
                return web.Response(text="（暂无日志）", content_type="text/plain")
            try:
                content = log_file.read_text(encoding="utf-8")
            except Exception as e:
                logger.error("读取日志文件失败: %s", str(e))
                return web.Response(text="读取日志失败", content_type="text/plain", status=500)
            return web.Response(text=content, content_type="text/plain")

        # 无 batch_id：拼接目录下所有批次日志
        if log_dir.is_dir():
            log_files = sorted(log_dir.glob("*.log"))
            if not log_files:
                return web.Response(text="（暂无日志）", content_type="text/plain")
            parts = []
            for lf in log_files:
                try:
                    parts.append(lf.read_text(encoding="utf-8"))
                except Exception:
                    parts.append(f"（读取 {lf.name} 失败）")
            return web.Response(
                text="\n".join(parts), content_type="text/plain"
            )

        # 兼容旧结构：logs/{pid}.log
        old_log = self._logs_dir / f"{pipeline_id}.log"
        if old_log.exists():
            try:
                content = old_log.read_text(encoding="utf-8")
            except Exception as e:
                logger.error("读取日志文件失败: %s", str(e))
                return web.Response(text="读取日志失败", content_type="text/plain", status=500)
            return web.Response(text=content, content_type="text/plain")

        return web.Response(text="（暂无日志）", content_type="text/plain")

    async def handle_delete_log(self, request: web.Request) -> web.Response:
        """删除指定流水线的日志（目录或文件）"""
        pipeline_id = request.match_info["pipeline_id"]

        # 新结构：删除整个 logs/{pid}/ 目录
        log_dir = self._logs_dir / pipeline_id
        if log_dir.is_dir():
            import shutil
            shutil.rmtree(log_dir, ignore_errors=True)

        # 兼容旧结构
        old_log = self._logs_dir / f"{pipeline_id}.log"
        old_log.unlink(missing_ok=True)

        logger.info("已删除日志: pipeline_id=%s", pipeline_id)
        return web.json_response({"deleted": True})

    async def handle_delete(self, request: web.Request) -> web.Response:
        """删除指定流水线的 Neo4j 图数据 + 全部 Postgres 数据 + 日志"""
        pipeline_id = request.match_info["pipeline_id"]

        # 1. 删除 Neo4j 节点（DETACH DELETE 自动删除关联边）
        neo4j_deleted = 0
        try:
            async with self._neo4j.session() as session:
                result = await session.run(
                    "MATCH (n:Entity {pipeline_id: $pid}) DETACH DELETE n",
                    pid=pipeline_id,
                )
                summary = await result.consume()
                neo4j_deleted = summary.counters.nodes_deleted
        except Exception as e:
            logger.error("删除 Neo4j 数据失败: %s", str(e))
            return web.json_response({"error": "删除图数据库失败"}, status=500)

        # 2. 按外键依赖顺序删除 Postgres 数据（含快照）
        try:
            # 清理快照表
            await self._db.fused_snapshots.delete_by_pipeline(pipeline_id)
            await self._db.fused_triples.delete_by_pipeline(pipeline_id)
            await self._db.fused_entities.delete_by_pipeline(pipeline_id)
            await self._db.fused_relations.delete_by_pipeline(pipeline_id)
            await self._db.raw_triples.delete_by_pipeline(pipeline_id)
            await self._db.source_texts.delete_by_pipeline(pipeline_id)
            await self._db.raw_entities.delete_by_pipeline(pipeline_id)
            await self._db.raw_relations.delete_by_pipeline(pipeline_id)
            await self._db.pipelines.delete_by_pipeline(pipeline_id)
        except Exception as e:
            logger.error("删除 Postgres 数据失败: %s", str(e))
            return web.json_response({"error": "删除数据库失败"}, status=500)

        # 3. 删除日志（目录 + 兼容旧文件）
        log_dir = self._logs_dir / pipeline_id
        if log_dir.is_dir():
            import shutil
            shutil.rmtree(log_dir, ignore_errors=True)
        old_log = self._logs_dir / f"{pipeline_id}.log"
        old_log.unlink(missing_ok=True)

        logger.info("已删除流水线: pipeline_id=%s (Neo4j 节点: %d)", pipeline_id, neo4j_deleted)
        return web.json_response({"deleted": True, "neo4j_nodes_deleted": neo4j_deleted})
