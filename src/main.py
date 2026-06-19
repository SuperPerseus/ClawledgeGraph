"""Graph RAG 后端服务入口"""

import asyncio
import argparse
import logging
import os
from pathlib import Path

from aiohttp import web
from dotenv import load_dotenv

from app.llm import LLMController
from app.knowledge import VectorController
from app.postgres_driver import PostgresController
from app.postgres_driver.postgres_controller import create_controller_from_env
from app.neo4j_driver import Neo4jController
from app.routes import QaRouteHandler, PipelineRouteHandler, UserRouteHandler, MemoryRouteHandler, ConversationRouteHandler, AdminRouteHandler, setup_routes, jwt_middleware
from app.user_profile import AuthService, MemoryService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

_SRC_DIR = Path(__file__).resolve().parent
CLIENT_DIST = _SRC_DIR.parent / "client" / "dist"
DATASET_DIR = _SRC_DIR.parent / "dataset"
LOGS_DIR = _SRC_DIR / "logs"


async def create_app() -> web.Application:
    load_dotenv()

    # CORS 中间件：必须在 jwt_middleware 之前处理 OPTIONS 预检请求
    @web.middleware
    async def cors_middleware(request: web.Request, handler):
        if request.method == "OPTIONS":
            resp = web.Response()
        else:
            resp = await handler(request)
        resp.headers["Access-Control-Allow-Origin"] = os.getenv(
            "CORS_ALLOW_ORIGIN", "http://localhost:5173"
        )
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        return resp

    # SPA 静态文件中间件：API 路由未匹配时，尝试返回前端静态文件或 index.html
    @web.middleware
    async def spa_middleware(request: web.Request, handler):
        try:
            return await handler(request)
        except web.HTTPNotFound:
            # 仅处理 GET 请求；非 GET（如 POST 到错误路径）应正常返回 404
            if request.method != "GET" or not CLIENT_DIST.exists():
                raise

            # 请求路径 → dist 目录下的相对路径
            rel = request.path.lstrip("/") or "index.html"

            # 安全校验：阻止路径穿越
            try:
                target = (CLIENT_DIST / rel).resolve()
                if not str(target).startswith(str(CLIENT_DIST.resolve())):
                    return web.FileResponse(CLIENT_DIST / "index.html")
            except (ValueError, OSError):
                return web.FileResponse(CLIENT_DIST / "index.html")

            # 命中静态文件则直接返回，否则回退 index.html（前端路由）
            if target.is_file():
                return web.FileResponse(target)
            return web.FileResponse(CLIENT_DIST / "index.html")

    # 创建应用：中间件执行顺序为 spa → cors → jwt → 路由 handler
    # spa_middleware 在最外层捕获 404，将未匹配的 GET 请求回退到前端
    app = web.Application(middlewares=[spa_middleware, cors_middleware, jwt_middleware])

    llm = await LLMController(
        api_key=os.getenv("OPENAI_API_KEY"),
        base_url=os.getenv("OPENAI_BASE_URL"),
        model=os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
        max_concurrency=int(os.getenv("LLM_MAX_CONCURRENCY", 5)),
        max_retries=int(os.getenv("LLM_MAX_RETRIES", 3)),
        timeout=float(os.getenv("LLM_REQUEST_TIMEOUT", 600.0)),
    )
    vec = VectorController(
        api_key=os.getenv("OPENAI_EMBEDDING_API_KEY") or os.getenv("OPENAI_API_KEY"),
        base_url=os.getenv("OPENAI_EMBEDDING_BASE_URL") or os.getenv("OPENAI_BASE_URL"),
        model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-large"),
        dimensions=int(os.getenv("EMBEDDING_VECTOR_DIM", 2000)),
        max_concurrency=int(os.getenv("VECTOR_MAX_CONCURRENCY", 50)),
        max_retries=int(os.getenv("VECTOR_MAX_RETRIES", 3)),
        timeout=float(os.getenv("VECTOR_REQUEST_TIMEOUT", 600.0)),
    )
    await vec.connect()

    db = await create_controller_from_env()
    await db.setup_schema()

    neo4j = await Neo4jController(
        host=os.getenv("NEO4J_HOST", "localhost"),
        port=int(os.getenv("NEO4J_PORT", 7687)),
        user=os.getenv("NEO4J_USER", "neo4j"),
        password=os.getenv("NEO4J_PASSWORD", ""),
        database=os.getenv("NEO4J_DATABASE", "neo4j"),
    )

    qa_handler = QaRouteHandler(db=db, neo4j=neo4j, vec=vec, llm=llm)
    pipeline_handler = PipelineRouteHandler(
        db=db, llm=llm, vec=vec, neo4j=neo4j,
        dataset_dir=DATASET_DIR,
        logs_dir=LOGS_DIR,
    )

    # 初始化用户认证和记忆服务
    auth_service = AuthService(
        user_repo=db.users,
        pepper=os.getenv("PASSWORD_PEPPER"),
        jwt_secret=os.getenv("JWT_SECRET_KEY"),
        jwt_expire_hours=int(os.getenv("JWT_EXPIRE_HOURS", "24"))
    )

    memory_service = MemoryService(
        memory_repo=db.memories,
        neo4j_controller=neo4j,
        llm_controller=llm,
        max_memory_limit=int(os.getenv("MAX_MEMORY_LIMIT", "100")),
        max_return_tokens=int(os.getenv("MAX_RETURN_TOKENS", "2000"))
    )

    user_handler = UserRouteHandler(auth_service=auth_service)
    memory_handler = MemoryRouteHandler(
        memory_service=memory_service,
        user_repo=db.users
    )
    conversation_handler = ConversationRouteHandler(conversation_repo=db.conversations)
    admin_handler = AdminRouteHandler(
        user_repo=db.users,
        memory_service=memory_service,
    )

    setup_routes(
        app, qa_handler, pipeline_handler,
        user_handler, memory_handler, conversation_handler, admin_handler,
    )

    if CLIENT_DIST.exists():
        logger.info("托管前端静态文件: %s", CLIENT_DIST)
    else:
        logger.warning("前端构建目录不存在，跳过静态文件托管: %s", CLIENT_DIST)

    app["llm"] = llm
    app["vec"] = vec
    app["db"] = db
    app["neo4j"] = neo4j
    app["auth_service"] = auth_service
    app["memory_service"] = memory_service

    async def on_cleanup(_app):
        await neo4j.close()
        await db.close()
        await vec.close()
        await llm.close()
        logger.info("所有控制器资源已释放")

    app.on_cleanup.append(on_cleanup)
    return app


async def main():
    parser = argparse.ArgumentParser(description="Graph RAG 后端服务")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址")
    parser.add_argument("--port", type=int, default=8081, help="监听端口")
    args = parser.parse_args()

    app = await create_app()
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, args.host, args.port)
    await site.start()

    logger.info("Graph RAG 后端服务已启动: http://%s:%d", args.host, args.port)
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
