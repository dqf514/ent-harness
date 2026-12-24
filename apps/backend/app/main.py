from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.routing import Route

from app.core.config import settings
from app.core.db import SessionLocal, init_db
from app.core.errors import AppError
from app.core.registry import ModuleRegistry
from app.modules import get_modules
from app.modules.iam.service import seed_defaults

logger = logging.getLogger("ent")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    async with SessionLocal() as db:
        await seed_defaults(db)
        from app.modules.finance.service import seed_defaults as seed_finance_defaults
        from app.modules.ai.service import seed_defaults as seed_ai_defaults

        await seed_finance_defaults(db)
        await seed_ai_defaults(db)
        await db.commit()
    logger.info("Ent Harness backend ready (env=%s)", settings.env)
    mcp = getattr(app.state, "mcp", None)
    try:
        if mcp is not None:
            # FastMCP streamable-http 的 session manager 必须运行在应用 lifespan 内
            async with mcp.session_manager.run():
                yield
        else:
            yield
    finally:
        from app.modules.agent.runtime import bridge

        await bridge.close_all()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    registry = ModuleRegistry()
    for spec in get_modules():
        registry.register(spec)
    registry.install(app)
    app.state.registry = registry

    # 统一 Agent 工具链：各模块 tools.py → 注册表 → MCP / 审批服务
    from app.modules.agent import mcp_server as agent_mcp
    from app.modules.agent import service as agent_service

    agent_service.bind_tools(registry.tool_catalog())
    mcp = agent_mcp.build_mcp(registry)
    app.state.mcp = mcp
    # 直挂 ASGI 子应用（不用 Mount：避免 POST 307 到带尾斜杠路径）
    app.routes.append(
        Route(
            f"{settings.api_prefix}/mcp",
            endpoint=agent_mcp.build_asgi_app(mcp),
            methods=["GET", "POST", "DELETE"],
            name="agent_mcp",
        )
    )

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True, "app": settings.app_name, "env": settings.env}

    @app.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            {"code": exc.code, "message": exc.message, "detail": exc.detail},
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            {"code": "validation_error", "message": "请求参数不合法", "detail": exc.errors()},
            status_code=422,
        )

    return app


app = create_app()
