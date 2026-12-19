"""FastAPI application factory for Project NOVA."""

import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Optional
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from nova.agent.orchestrator import NovaAgent
from nova.api.routes import router, shutdown_missions
from nova.api.schemas import APIErrorResponse, ErrorDetail
from nova.api.websocket import LiveBroadcastHub, live_hub, ws_router
from nova.identity.manager import IdentityManager
from nova.memory.knowledge_graph import KnowledgeGraphStore
from nova.model.exceptions import ModelProviderError
from nova.model.mock import MockProvider
from nova.search.live import Engine, LiveResearch
from nova.model.provider import ModelProvider


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and clean resource shutdown."""
    app.state.start_time = time.time()
    try:
        yield
    finally:
        agent: Optional[NovaAgent] = getattr(app.state, "agent", None)
        try:
            if agent is not None:
                await shutdown_missions(app.state.missions)
                await agent.close()
        finally:
            await app.state.graph_store.close()


def create_app(
    agent: Optional[NovaAgent] = None,
    provider: Optional[ModelProvider] = None,
    identity_path: Optional[str] = None,
    web_engine: Engine | None = None,
) -> FastAPI:
    """Construct and configure a production FastAPI application instance."""
    app = FastAPI(
        title="Nova Cognitive Agent API",
        version="1.0.0",
        description="Asynchronous conversational API and WebSocket streaming interface for Project NOVA.",
        lifespan=lifespan,
    )

    app.state.missions = {}
    app.state.web_research = LiveResearch(web_engine) if web_engine else None
    app.state.live_hub = LiveBroadcastHub()
    app.state.graph_store = KnowledgeGraphStore(
        db_url="sqlite+aiosqlite:///data/memory/nova_memory.db"
    )

    # Initialize agent on app state
    if agent is not None:
        app.state.agent = agent
    else:
        active_provider = provider or MockProvider()
        active_identity = IdentityManager(config_path=identity_path)
        app.state.agent = NovaAgent(
            provider=active_provider,
            identity_manager=active_identity,
        )

    app.state.start_time = time.time()

    # CORS Middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Security Headers Middleware
    @app.middleware("http")
    async def add_security_headers(request: Request, call_next: Any) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    # Centralized Exception Handlers
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Sanitize error detail records to ensure JSON serializability
        clean_errors = jsonable_encoder(exc.errors())
        error_resp = APIErrorResponse(
            success=False,
            error=ErrorDetail(
                code="VALIDATION_ERROR",
                message="Request payload failed validation schema.",
                details=clean_errors,
            ),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=error_resp.model_dump(),
        )

    @app.exception_handler(StarletteHTTPException)
    async def starlette_http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        error_resp = APIErrorResponse(
            success=False,
            error=ErrorDetail(
                code=f"HTTP_{exc.status_code}",
                message=str(exc.detail),
            ),
            status_code=exc.status_code,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=error_resp.model_dump(),
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(
        request: Request, exc: HTTPException
    ) -> JSONResponse:
        error_resp = APIErrorResponse(
            success=False,
            error=ErrorDetail(
                code=f"HTTP_{exc.status_code}",
                message=str(exc.detail),
            ),
            status_code=exc.status_code,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=error_resp.model_dump(),
        )

    @app.exception_handler(ModelProviderError)
    async def model_provider_exception_handler(
        request: Request, exc: ModelProviderError
    ) -> JSONResponse:
        error_resp = APIErrorResponse(
            success=False,
            error=ErrorDetail(
                code="MODEL_PROVIDER_ERROR",
                message=f"Underlying model provider failed: {exc}",
            ),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=error_resp.model_dump(),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        error_resp = APIErrorResponse(
            success=False,
            error=ErrorDetail(
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal server error occurred.",
            ),
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=error_resp.model_dump(),
        )

    # Register Routers
    app.include_router(router)
    app.include_router(ws_router)

    # Direct top-level WebSocket /ws/live route
    from nova.api.websocket import websocket_live_endpoint
    app.add_api_websocket_route("/ws/live", websocket_live_endpoint)

    # Static file mounting & SPA Web GUI Dashboard routing
    from pathlib import Path
    from fastapi.responses import FileResponse, HTMLResponse
    from fastapi.staticfiles import StaticFiles

    web_dir = Path(__file__).resolve().parent.parent / "ui" / "web"
    if web_dir.exists():
        app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

        @app.get("/dashboard", include_in_schema=False)
        @app.get("/dashboard/{full_path:path}", include_in_schema=False)
        async def serve_dashboard(full_path: str = "") -> FileResponse:
            index_file = web_dir / "index.html"
            if index_file.exists():
                return FileResponse(str(index_file), media_type="text/html")
            return HTMLResponse("<h1>Nova Dashboard is initializing...</h1>", status_code=200)

        @app.get("/", include_in_schema=False)
        async def serve_root() -> FileResponse:
            index_file = web_dir / "index.html"
            if index_file.exists():
                return FileResponse(str(index_file), media_type="text/html")
            return HTMLResponse("<h1>Project NOVA Cognitive Agent API</h1><p>Visit <a href='/docs'>/docs</a> or <a href='/dashboard'>/dashboard</a></p>", status_code=200)

    return app


# Default app instance
app = create_app()
app.state.live_hub = live_hub

