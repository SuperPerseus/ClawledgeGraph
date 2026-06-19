"""用户记忆功能相关路由"""

import asyncio
import logging
from typing import Optional
from uuid import UUID

from aiohttp import web

from ..user_profile import MemoryService, UserRepo

from .base import BaseRouteHandler

logger = logging.getLogger(__name__)

# 记忆整合整体超时（秒）：三次串行 LLM 调用，单次最长 60s，留 30s 余量
_MEMORY_TRIGGER_TIMEOUT = 210.0


class MemoryRouteHandler(BaseRouteHandler):
    """用户记忆功能路由处理器"""

    def __init__(self, memory_service: MemoryService, user_repo: UserRepo):
        self._memory_service = memory_service
        self._user_repo = user_repo

    def _get_user_id(self, request: web.Request) -> Optional[UUID]:
        """从请求中获取user_id（由jwt中间件注入，未认证时返回None）"""
        return request.get('user_id')

    async def handle_memory_trigger(self, request: web.Request) -> web.Response:
        """
        POST /api/memory/trigger
        触发记忆整合流程（用户点击"进行记忆"按钮时调用）

        Headers: Authorization: Bearer <token>
        Body: {"dialogue": "..."}
        Response: {"success": true, "forgotten": 2, "updated": 1, "added": 3, "final_count": 15}
        """
        user_id = self._get_user_id(request)
        if not user_id:
            return self._json_response({"error": "未认证"}, 401)

        try:
            body = await request.json()
        except Exception:
            return self._json_response({"error": "无效的JSON请求体"}, 400)

        dialogue = body.get("dialogue", "").strip()
        if not dialogue:
            return self._json_response({"error": "对话内容不能为空"}, 400)

        try:
            # 获取用户信息（主要是neo4j_label）
            user_record = await self._user_repo.get_by_id(user_id)
            if not user_record:
                return self._json_response({"error": "用户不存在"}, 404)

            neo4j_label = user_record["neo4j_label"]

            # 步骤一+二：信息提取 → 三元组转化（加超时保护）
            async def _extract_pipeline():
                logger.info("开始提取用户 %s 的记忆信息", user_id)
                extracted_info = await self._memory_service.extract_info(dialogue)
                logger.info("开始转化用户 %s 的三元组", user_id)
                return await self._memory_service.convert_to_triples(extracted_info)

            try:
                new_triples = await asyncio.wait_for(
                    _extract_pipeline(), timeout=_MEMORY_TRIGGER_TIMEOUT
                )
            except asyncio.TimeoutError:
                logger.error("记忆提取超时（>%.0fs），用户 %s", _MEMORY_TRIGGER_TIMEOUT, user_id)
                return self._json_response({"error": "记忆提取超时，请稍后重试"}, 504)

            if not new_triples:
                return self._json_response({
                    "success": True,
                    "message": "未从对话中提取到新信息",
                    "forgotten": 0,
                    "updated": 0,
                    "added": 0,
                    "final_count": 0
                })

            # 步骤三：记忆整合（加超时保护）
            logger.info("开始整合用户 %s 的记忆", user_id)
            try:
                result = await asyncio.wait_for(
                    self._memory_service.integrate_memories(
                        user_id=user_id,
                        neo4j_label=neo4j_label,
                        new_triples=new_triples,
                    ),
                    timeout=_MEMORY_TRIGGER_TIMEOUT,
                )
            except asyncio.TimeoutError:
                logger.error("记忆整合超时（>%.0fs），用户 %s", _MEMORY_TRIGGER_TIMEOUT, user_id)
                return self._json_response({"error": "记忆整合超时，请稍后重试"}, 504)

            return self._json_response({
                "success": True,
                "message": "记忆整合完成",
                "forgotten": result.forgotten,
                "updated": result.updated,
                "added": result.added,
                "final_count": result.final_count
            })

        except Exception as e:
            logger.error("记忆整合失败: %s", e, exc_info=True)
            return self._json_response({"error": f"记忆整合失败: {str(e)}"}, 500)

    async def handle_get_memories(self, request: web.Request) -> web.Response:
        """
        GET /api/memory/memories
        获取用户的全部记忆

        Headers: Authorization: Bearer <token>
        Response: {"memories": [...]}
        """
        user_id = self._get_user_id(request)
        if not user_id:
            return self._json_response({"error": "未认证"}, 401)

        try:
            memories = await self._memory_service.get_personal_memories(user_id)
            return self._json_response({"memories": memories})
        except Exception as e:
            logger.error("获取记忆失败: %s", e, exc_info=True)
            return self._json_response({"error": f"获取记忆失败: {str(e)}"}, 500)

    async def handle_get_personal_context(self, request: web.Request) -> web.Response:
        """
        GET /api/memory/context
        获取个人档案上下文文本（用于RAG增强）

        Headers: Authorization: Bearer <token>
        Response: {"context": "..."}
        """
        user_id = self._get_user_id(request)
        if not user_id:
            return self._json_response({"error": "未认证"}, 401)

        try:
            context = await self._memory_service.get_personal_context(user_id)
            return self._json_response({"context": context})
        except Exception as e:
            logger.error("获取个人档案失败: %s", e, exc_info=True)
            return self._json_response({"error": f"获取个人档案失败: {str(e)}"}, 500)

    async def handle_delete_memory(self, request: web.Request) -> web.Response:
        """
        DELETE /api/memory/memories/{memory_id}
        删除单条记忆（同时从 Postgres 和 Neo4j 中移除）

        Headers: Authorization: Bearer <token>
        Response: {"success": true}
        """
        user_id = self._get_user_id(request)
        if not user_id:
            return self._json_response({"error": "未认证"}, 401)

        # 解析路径参数中的 memory_id
        raw_id = request.match_info.get("memory_id", "")
        try:
            memory_id = UUID(raw_id)
        except (ValueError, AttributeError):
            return self._json_response({"error": "无效的记忆ID"}, 400)

        try:
            # 获取用户信息（需要 neo4j_label 来重建子图）
            user_record = await self._user_repo.get_by_id(user_id)
            if not user_record:
                return self._json_response({"error": "用户不存在"}, 404)

            neo4j_label = user_record["neo4j_label"]

            deleted = await self._memory_service.delete_single_memory(
                user_id=user_id,
                memory_id=memory_id,
                neo4j_label=neo4j_label,
            )
            if not deleted:
                return self._json_response({"error": "记忆不存在或无权删除"}, 404)

            return self._json_response({"success": True})
        except Exception as e:
            logger.error("删除记忆失败: %s", e, exc_info=True)
            return self._json_response({"error": f"删除记忆失败: {str(e)}"}, 500)
