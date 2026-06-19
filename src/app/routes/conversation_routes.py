"""用户对话历史相关路由"""

import logging
from typing import Optional
from uuid import UUID

from aiohttp import web

from ..postgres_driver.conversation_repo import ConversationRepo
from .base import BaseRouteHandler

logger = logging.getLogger(__name__)


class ConversationRouteHandler(BaseRouteHandler):
    """对话历史路由处理器

    路由约定：
        GET    /api/conversations          — 列出当前用户全部对话（仅元数据）
        GET    /api/conversations/{id}     — 获取某对话及完整消息列表
        POST   /api/conversations          — 创建新对话（含初始消息）
        PUT    /api/conversations/{id}     — 更新对话标题/消息列表
        DELETE /api/conversations/{id}     — 删除对话

    所有端点均需 JWT 认证（user_id 由 jwt_middleware 注入 request['user_id']）。
    """

    def __init__(self, conversation_repo: ConversationRepo):
        self._repo = conversation_repo

    # ------------------------------------------------------------------
    # 工具
    # ------------------------------------------------------------------

    def _get_user_id(self, request: web.Request) -> Optional[UUID]:
        return request.get("user_id")

    # ------------------------------------------------------------------
    # 路由处理器
    # ------------------------------------------------------------------

    async def handle_list(self, request: web.Request) -> web.Response:
        """GET /api/conversations — 列出用户全部对话（元数据，不含消息体）"""
        user_id = self._get_user_id(request)
        if not user_id:
            return self._json_response({"error": "未认证"}, 401)

        try:
            rows = await self._repo.list_by_user(user_id)
            conversations = [
                {
                    "id":          str(r["id"]),
                    "pipeline_id": r["pipeline_id"],
                    "title":       r["title"],
                    "created_at":  r["created_at"],
                }
                for r in rows
            ]
            return self._json_response({"conversations": conversations})
        except Exception as e:
            logger.error("获取对话列表失败: %s", e, exc_info=True)
            return self._json_response({"error": f"获取对话列表失败: {e}"}, 500)

    async def handle_get(self, request: web.Request) -> web.Response:
        """GET /api/conversations/{id} — 获取单个对话及消息列表"""
        user_id = self._get_user_id(request)
        if not user_id:
            return self._json_response({"error": "未认证"}, 401)

        try:
            conv_id = UUID(request.match_info["id"])
        except (ValueError, KeyError):
            return self._json_response({"error": "无效的对话ID"}, 400)

        try:
            conv = await self._repo.get_with_messages(conv_id, user_id)
            if conv is None:
                return self._json_response({"error": "对话不存在"}, 404)
            return self._json_response(conv)
        except Exception as e:
            logger.error("获取对话失败: %s", e, exc_info=True)
            return self._json_response({"error": f"获取对话失败: {e}"}, 500)

    async def handle_create(self, request: web.Request) -> web.Response:
        """POST /api/conversations — 创建新对话

        Body:
          {
            "id":          "<uuid>",         # 前端生成，全局唯一
            "pipeline_id": "<str>",
            "title":       "<str>",
            "created_at":  <number>,         # 毫秒时间戳
            "messages":    [{"role":..., "content":...}, ...]
          }
        """
        user_id = self._get_user_id(request)
        if not user_id:
            return self._json_response({"error": "未认证"}, 401)

        try:
            body = await request.json()
        except Exception:
            return self._json_response({"error": "无效的JSON请求体"}, 400)

        # 参数校验
        raw_id      = body.get("id", "")
        pipeline_id = body.get("pipeline_id", "").strip()
        title       = body.get("title", "新对话").strip() or "新对话"
        created_at  = body.get("created_at")
        messages    = body.get("messages", [])

        if not raw_id:
            return self._json_response({"error": "缺少对话ID"}, 400)
        if not pipeline_id:
            return self._json_response({"error": "缺少pipeline_id"}, 400)
        if not isinstance(created_at, (int, float)):
            return self._json_response({"error": "created_at 必须为数字"}, 400)
        if not isinstance(messages, list):
            return self._json_response({"error": "messages 必须为列表"}, 400)

        try:
            conv_id = UUID(raw_id)
        except ValueError:
            return self._json_response({"error": "对话ID格式错误"}, 400)

        try:
            result = await self._repo.create(
                user_id=user_id,
                conv_id=conv_id,
                pipeline_id=pipeline_id,
                title=title,
                created_at=int(created_at),
                messages=messages,
            )
            return self._json_response(result, 201)
        except Exception as e:
            logger.error("创建对话失败: %s", e, exc_info=True)
            return self._json_response({"error": f"创建对话失败: {e}"}, 500)

    async def handle_update(self, request: web.Request) -> web.Response:
        """PUT /api/conversations/{id} — 更新对话标题和/或消息列表

        Body（均可选）:
          {"title": "<str>", "messages": [...]}
        """
        user_id = self._get_user_id(request)
        if not user_id:
            return self._json_response({"error": "未认证"}, 401)

        try:
            conv_id = UUID(request.match_info["id"])
        except (ValueError, KeyError):
            return self._json_response({"error": "无效的对话ID"}, 400)

        try:
            body = await request.json()
        except Exception:
            return self._json_response({"error": "无效的JSON请求体"}, 400)

        title    = body.get("title")
        messages = body.get("messages")

        if title is not None and not isinstance(title, str):
            return self._json_response({"error": "title 必须为字符串"}, 400)
        if messages is not None and not isinstance(messages, list):
            return self._json_response({"error": "messages 必须为列表"}, 400)

        try:
            ok = await self._repo.update(
                conv_id=conv_id,
                user_id=user_id,
                title=title,
                messages=messages,
            )
            if not ok:
                return self._json_response({"error": "对话不存在或无权限"}, 404)
            return self._json_response({"success": True})
        except Exception as e:
            logger.error("更新对话失败: %s", e, exc_info=True)
            return self._json_response({"error": f"更新对话失败: {e}"}, 500)

    async def handle_delete(self, request: web.Request) -> web.Response:
        """DELETE /api/conversations/{id} — 删除对话"""
        user_id = self._get_user_id(request)
        if not user_id:
            return self._json_response({"error": "未认证"}, 401)

        try:
            conv_id = UUID(request.match_info["id"])
        except (ValueError, KeyError):
            return self._json_response({"error": "无效的对话ID"}, 400)

        try:
            ok = await self._repo.delete(conv_id, user_id)
            if not ok:
                return self._json_response({"error": "对话不存在或无权限"}, 404)
            return self._json_response({"success": True})
        except Exception as e:
            logger.error("删除对话失败: %s", e, exc_info=True)
            return self._json_response({"error": f"删除对话失败: {e}"}, 500)
