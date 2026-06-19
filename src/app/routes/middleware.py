"""应用级 HTTP 中间件"""

import json
import logging

from aiohttp import web

from .base import _serialize

logger = logging.getLogger(__name__)


def _err(msg: str, status: int) -> web.Response:
    """构建统一格式的错误响应（与 BaseRouteHandler._json_response 保持一致）。"""
    return web.Response(
        text=json.dumps({"error": msg}, ensure_ascii=False, default=_serialize),
        content_type="application/json",
        status=status,
    )


@web.middleware
async def jwt_middleware(request: web.Request, handler):
    """
    JWT 认证中间件。
    对受保护路径进行 token 校验；/api/auth/ 直接放行。
    """
    # 前缀不带尾斜杠，既匹配 /api/conversations 也匹配 /api/conversations/{id}
    protected_prefixes = (
        "/api/memory", "/api/user", "/api/qa",
        "/api/conversations", "/api/admin",
    )

    if not any(
        request.path == p or request.path.startswith(p + "/")
        for p in protected_prefixes
    ):
        return await handler(request)

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return _err("缺少认证token", 401)

    token = auth_header[len("Bearer "):]

    auth_service = request.app.get("auth_service")
    if not auth_service:
        return _err("服务未初始化", 500)

    user_id = auth_service.verify_token(token)
    if not user_id:
        return _err("token无效或已过期", 401)

    request["user_id"] = user_id
    return await handler(request)
