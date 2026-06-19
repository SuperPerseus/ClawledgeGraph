"""用户认证相关路由"""

import logging

from aiohttp import web

from ..user_profile import AuthService
from .base import BaseRouteHandler

logger = logging.getLogger(__name__)


class UserRouteHandler(BaseRouteHandler):
    """用户认证路由处理器"""

    def __init__(self, auth_service: AuthService):
        self._auth_service = auth_service

    async def handle_register(self, request: web.Request) -> web.Response:
        """
        POST /api/auth/register
        用户注册

        Body: {"username": "...", "password": "..."}
        Response: {"user_id": "...", "username": "...", "token": "..."}
        """
        try:
            body = await request.json()
        except Exception:
            return self._json_response({"error": "无效的JSON请求体"}, 400)

        username = body.get("username", "").strip()
        password = body.get("password", "")

        if not username:
            return self._json_response({"error": "用户名不能为空"}, 400)
        if not password or len(password) < 6:
            return self._json_response({"error": "密码长度不能少于6位"}, 400)

        try:
            user = await self._auth_service.register(username, password)
            if not user:
                return self._json_response({"error": "用户名已存在"}, 409)

            token = self._auth_service.generate_token(user.id)

            return self._json_response({
                "user_id": str(user.id),
                "username": user.username,
                "token": token
            })
        except Exception as e:
            logger.error("注册失败: %s", e, exc_info=True)
            return self._json_response({"error": f"注册失败: {str(e)}"}, 500)

    async def handle_login(self, request: web.Request) -> web.Response:
        """
        POST /api/auth/login
        用户登录

        Body: {"username": "...", "password": "..."}
        Response: {"user_id": "...", "username": "...", "token": "..."}
        """
        try:
            body = await request.json()
        except Exception:
            return self._json_response({"error": "无效的JSON请求体"}, 400)

        username = body.get("username", "").strip()
        password = body.get("password", "")

        if not username or not password:
            return self._json_response({"error": "用户名和密码不能为空"}, 400)

        try:
            user = await self._auth_service.login(username, password)
            if not user:
                return self._json_response({"error": "用户名或密码错误"}, 401)

            token = self._auth_service.generate_token(user.id)

            return self._json_response({
                "user_id": str(user.id),
                "username": user.username,
                "token": token
            })
        except Exception as e:
            logger.error("登录失败: %s", e, exc_info=True)
            return self._json_response({"error": f"登录失败: {str(e)}"}, 500)
