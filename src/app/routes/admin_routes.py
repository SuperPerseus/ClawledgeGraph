"""管理员相关路由：用户列表、删除用户

权限模型：依赖 jwt_middleware 注入的 user_id，再校验该用户的 username 是否为
"admin"。非管理员一律返回 403。
"""

import logging
from typing import Optional
from uuid import UUID

from aiohttp import web

from ..user_profile import MemoryService, UserRepo
from .base import BaseRouteHandler

logger = logging.getLogger(__name__)

ADMIN_USERNAME = "admin"


class AdminRouteHandler(BaseRouteHandler):
    """管理员路由处理器"""

    def __init__(self, user_repo: UserRepo, memory_service: MemoryService):
        self._user_repo = user_repo
        self._memory_service = memory_service

    async def _require_admin(self, request: web.Request) -> Optional[web.Response]:
        """
        校验当前请求来自管理员。
        通过返回 None 表示通过；否则返回错误响应供 handler 直接 return。
        """
        user_id: Optional[UUID] = request.get("user_id")
        if not user_id:
            return self._json_response({"error": "未认证"}, 401)

        record = await self._user_repo.get_by_id(user_id)
        if not record:
            return self._json_response({"error": "用户不存在"}, 404)

        if record["username"] != ADMIN_USERNAME:
            return self._json_response({"error": "需要管理员权限"}, 403)

        return None

    async def handle_list_users(self, request: web.Request) -> web.Response:
        """
        GET /api/admin/users
        列出全部用户（仅管理员）
        """
        forbidden = await self._require_admin(request)
        if forbidden:
            return forbidden

        try:
            records = await self._user_repo.list_users()
            users = [
                {
                    "user_id": str(r["id"]),
                    "username": r["username"],
                    "neo4j_label": r["neo4j_label"],
                    "created_at": r["created_at"],
                    "is_active": r["is_active"],
                }
                for r in records
            ]
            return self._json_response({"users": users})
        except Exception as e:
            logger.error("列出用户失败: %s", e, exc_info=True)
            return self._json_response({"error": f"列出用户失败: {str(e)}"}, 500)

    async def handle_delete_user(self, request: web.Request) -> web.Response:
        """
        DELETE /api/admin/users/{user_id}
        删除指定用户及其全部数据（Postgres 级联 + Neo4j 子图清理）
        """
        forbidden = await self._require_admin(request)
        if forbidden:
            return forbidden

        raw_id = request.match_info.get("user_id", "")
        try:
            target_id = UUID(raw_id)
        except (ValueError, AttributeError):
            return self._json_response({"error": "无效的用户ID"}, 400)

        admin_id: UUID = request["user_id"]
        if target_id == admin_id:
            return self._json_response({"error": "不能删除当前登录的管理员账号"}, 400)

        target = await self._user_repo.get_by_id(target_id)
        if not target:
            return self._json_response({"error": "用户不存在"}, 404)

        if target["username"] == ADMIN_USERNAME:
            return self._json_response({"error": "不能删除管理员账号"}, 400)

        neo4j_label = target["neo4j_label"]

        # 先清理 Neo4j 子图（失败则中止，避免 Postgres 删了但图谱残留）
        try:
            await self._memory_service.clear_user_neo4j_subgraph(neo4j_label)
        except Exception as e:
            logger.error("清理用户 %s 的 Neo4j 子图失败: %s", target_id, e, exc_info=True)
            return self._json_response({"error": f"清理图谱数据失败: {str(e)}"}, 500)

        # Postgres 硬删除（FK ON DELETE CASCADE 自动级联 user_memories /
        # memory_operations / conversations / conversation_messages）
        try:
            deleted = await self._user_repo.delete_by_id(target_id)
            if not deleted:
                return self._json_response({"error": "用户删除失败"}, 500)
        except Exception as e:
            logger.error("删除用户 %s 的 Postgres 数据失败: %s", target_id, e, exc_info=True)
            return self._json_response({"error": f"删除用户数据失败: {str(e)}"}, 500)

        logger.info("管理员 %s 删除用户 %s（%s）成功", admin_id, target_id, target["username"])
        return self._json_response({"success": True})
