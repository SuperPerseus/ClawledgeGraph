"""问答 API 路由处理器"""

import asyncio
import json
import logging

from aiohttp import web

from ..llm import LLMController
from ..knowledge import VectorController
from ..postgres_driver import PostgresController
from ..neo4j_driver import Neo4jController
from ..graph_rag import GraphRetriever, GraphQA
from .base import BaseRouteHandler

import os

logger = logging.getLogger(__name__)


class QaRouteHandler(BaseRouteHandler):
    """
    问答 API 路由处理器。
    管理 GraphQA 引擎实例池，按 pipeline_id 缓存避免重复初始化。
    """

    def __init__(self, db: PostgresController, neo4j: Neo4jController,
                 vec: VectorController, llm: LLMController):
        self._db = db
        self._neo4j = neo4j
        self._vec = vec
        self._llm = llm
        self._qa_cache: dict[str, GraphQA] = {}

    async def _get_qa(self, pipeline_id: str) -> GraphQA:
        """获取或创建指定 pipeline 的 GraphQA 引擎（内存缓存）"""
        if pipeline_id not in self._qa_cache:
            top_k = int(os.getenv("GRAPH_RAG_TOP_K", 5))
            max_hops = int(os.getenv("GRAPH_RAG_MAX_HOPS", 2))
            min_similarity = float(os.getenv("GRAPH_RAG_MIN_SIMILARITY", 0.45))
            max_rounds = int(os.getenv("GRAPH_RAG_MAX_CHAT_ROUNDS", 20))

            retriever = GraphRetriever(
                vec=self._vec, db=self._db, neo4j=self._neo4j,
                pipeline_id=pipeline_id,
                top_k=top_k, max_hops=max_hops,
                min_similarity=min_similarity,
            )
            self._qa_cache[pipeline_id] = GraphQA(
                retriever=retriever, llm=self._llm, max_rounds=max_rounds
            )
            logger.info("创建 GraphQA 引擎: %s", pipeline_id)
        return self._qa_cache[pipeline_id]

    async def _prepare_qa_context(
        self, request: web.Request
    ) -> tuple[GraphQA, str, list, str]:
        """
        解析请求体 → 校验参数 → 重建对话历史 → 并行检索图谱与个人档案。
        :return: (qa, question, triples, personal_context)
        :raises ValueError: 请求参数不合法
        """
        try:
            body = await request.json()
        except Exception:
            raise ValueError("无效的 JSON 请求体")

        pipeline_id = body.get("pipeline_id")
        question = body.get("question", "").strip()
        history = body.get("history", [])
        include_personal = body.get("include_personal", False)

        if not pipeline_id:
            raise ValueError("缺少 pipeline_id")
        if not question:
            raise ValueError("缺少 question")

        qa = await self._get_qa(pipeline_id)

        # 用前端传来的 history 重建对话上下文（通过公开方法，不穿透私有 _memory）
        qa.reload_history(history)

        # 并行执行：个人档案读取 与 图谱检索（两者无数据依赖，可同时进行）
        # user_id 由 jwt_middleware 注入到 request['user_id']
        user_id = request.get("user_id")
        if include_personal and user_id and "memory_service" in request.app:
            memory_service = request.app["memory_service"]
            personal_context, triples = await asyncio.gather(
                memory_service.get_personal_context(user_id),
                qa.retrieve(question),
            )
            logger.info(
                "并行完成：个人档案(%d chars) + 图谱检索(%d 条三元组)",
                len(personal_context), len(triples),
            )
        else:
            triples = await qa.retrieve(question)
            personal_context = ""

        return qa, question, triples, personal_context

    async def handle_pipelines(self, request: web.Request) -> web.Response:
        """GET /api/pipelines — 列出所有流水线，支持 ?status=completed 过滤"""
        try:
            status = request.query.get("status")
            pipelines = await self._db.pipelines.list_all(status=status)
            return self._json_response(list(pipelines))
        except Exception as e:
            logger.error("获取流水线列表失败: %s", str(e), exc_info=True)
            return self._json_response({"error": str(e)}, 500)

    async def handle_ask(self, request: web.Request) -> web.Response:
        """POST /api/qa/ask — 发送问题，返回 AI 回答"""
        try:
            qa, question, triples, personal_context = await self._prepare_qa_context(request)
        except ValueError as e:
            return self._json_response({"error": str(e)}, 400)
        except Exception as e:
            logger.error("问答失败: %s", str(e), exc_info=True)
            return self._json_response({"error": str(e)}, 500)

        try:
            answer = await qa.answer_with_triples(question, triples, personal_context)
            return self._json_response({"answer": answer})
        except Exception as e:
            logger.error("问答失败: %s", str(e), exc_info=True)
            return self._json_response({"error": str(e)}, 500)

    async def handle_ask_stream(self, request: web.Request) -> web.Response:
        """POST /api/qa/ask/stream — 发送问题，以 SSE 流式返回 AI 回答"""
        try:
            qa, question, triples, personal_context = await self._prepare_qa_context(request)
        except ValueError as e:
            return self._json_response({"error": str(e)}, 400)
        except Exception as e:
            logger.error("流式问答预处理失败: %s", str(e), exc_info=True)
            return self._json_response({"error": str(e)}, 500)

        # 建立 SSE 流式响应
        response = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",   # 禁止 Nginx 缓冲
            },
        )
        await response.prepare(request)

        try:
            async for chunk in qa.stream_with_triples(question, triples, personal_context):
                # SSE 格式：data: <内容>\n\n
                payload = json.dumps({"chunk": chunk}, ensure_ascii=False)
                await response.write(f"data: {payload}\n\n".encode("utf-8"))

            # 发送结束标记
            await response.write(b"data: [DONE]\n\n")
        except Exception as e:
            logger.error("流式问答生成失败: %s", str(e), exc_info=True)
            err_payload = json.dumps({"error": str(e)}, ensure_ascii=False)
            await response.write(f"data: {err_payload}\n\n".encode("utf-8"))
        finally:
            await response.write_eof()

        return response
