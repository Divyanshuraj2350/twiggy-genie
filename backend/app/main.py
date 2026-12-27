from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.routing import Route

from backend.app.commerce.auth_router import router as auth_router
from backend.app.commerce.router import router as commerce_router
from backend.app.core.config import settings
from backend.app.core.exceptions import AppError
from backend.app.core.rate_limit import RateLimitExceeded
from backend.app.evals_api.router import router as evals_router
from backend.app.genie.router import router as genie_router
from backend.app.mcp_server.server import create_mcp_asgi_app, mcp_server

logger = logging.getLogger(__name__)
mcp_asgi_app = create_mcp_asgi_app()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    for warning in settings.validate_production_settings():
        logger.warning("Production config warning: %s", warning)
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie API",
    version="0.6.0",
    description="Commerce backend, authentication, Streamable HTTP MCP server, Genie AI agent, and live tracking.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(_request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        headers={"Retry-After": str(exc.retry_after)},
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
            }
        },
    )


@app.exception_handler(AppError)
async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
            }
        },
    )


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "twiggy-genie-backend",
        "env": settings.app_env,
    }


app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(evals_router)
app.include_router(genie_router)

# Serve MCP Streamable HTTP at EXACTLY /mcp with zero /mcp/mcp nesting or 307 redirects.
app.router.routes.append(
    Route("/mcp", endpoint=mcp_asgi_app, methods=["GET", "POST", "DELETE", "OPTIONS"])
)
