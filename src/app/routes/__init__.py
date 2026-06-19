"""路由模块：注册所有 API 路由"""

from .base import BaseRouteHandler
from .middleware import jwt_middleware
from .qa_routes import QaRouteHandler
from .pipeline_routes import PipelineRouteHandler
from .user_routes import UserRouteHandler
from .memory_routes import MemoryRouteHandler
from .conversation_routes import ConversationRouteHandler
from .admin_routes import AdminRouteHandler

__all__ = [
    "BaseRouteHandler",
    "QaRouteHandler",
    "PipelineRouteHandler",
    "UserRouteHandler",
    "MemoryRouteHandler",
    "ConversationRouteHandler",
    "AdminRouteHandler",
    "jwt_middleware",
    "setup_routes",
]


def setup_routes(
    app,
    qa_handler: QaRouteHandler,
    pipeline_handler: PipelineRouteHandler,
    user_handler: UserRouteHandler = None,
    memory_handler: MemoryRouteHandler = None,
    conversation_handler: ConversationRouteHandler = None,
    admin_handler: AdminRouteHandler = None,
):
    """注册所有 API 路由到 aiohttp Application。"""
    app.router.add_get("/api/pipelines", qa_handler.handle_pipelines)
    app.router.add_post("/api/qa/ask", qa_handler.handle_ask)
    app.router.add_post("/api/qa/ask/stream", qa_handler.handle_ask_stream)
    pipeline_handler.register(app)

    if user_handler:
        app.router.add_post("/api/auth/register", user_handler.handle_register)
        app.router.add_post("/api/auth/login", user_handler.handle_login)

    if memory_handler:
        app.router.add_post("/api/memory/trigger", memory_handler.handle_memory_trigger)
        app.router.add_get("/api/memory/memories", memory_handler.handle_get_memories)
        app.router.add_delete("/api/memory/memories/{memory_id}", memory_handler.handle_delete_memory)
        app.router.add_get("/api/memory/context", memory_handler.handle_get_personal_context)

    if conversation_handler:
        app.router.add_get("/api/conversations", conversation_handler.handle_list)
        app.router.add_post("/api/conversations", conversation_handler.handle_create)
        app.router.add_get("/api/conversations/{id}", conversation_handler.handle_get)
        app.router.add_put("/api/conversations/{id}", conversation_handler.handle_update)
        app.router.add_delete("/api/conversations/{id}", conversation_handler.handle_delete)

    if admin_handler:
        app.router.add_get("/api/admin/users", admin_handler.handle_list_users)
        app.router.add_delete("/api/admin/users/{user_id}", admin_handler.handle_delete_user)
