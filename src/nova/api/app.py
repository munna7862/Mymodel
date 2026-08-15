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
from nova.api.routes import router
from nova.api.schemas import APIErrorResponse, ErrorDetail
from nova.api.websocket import ws_router
from nova.identity.manager import IdentityManager
from nova.model.exceptions import ModelProviderError
from nova.model.mock import MockProvider
from nova.model.provider import ModelProvider


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and clean resource shutdown."""
    app.state.start_time = time.time()
    yield
    # Cleanup resources on shutdown
    agent: Optional[NovaAgent] = getattr(app.state, "agent", None)
    if agent is not None:
        await agent.close()


def create_app(
    agent: Optional[NovaAgent] = None,
    provider: Optional[ModelProvider] = None,
    identity_path: Optional[str] = None,
) -> FastAPI:
    """Construct and configure a production FastAPI application instance."""
    app = FastAPI(
        title="Nova Cognitive Agent API",
        version="1.0.0",
        description="Asynchronous conversational API and WebSocket streaming interface for Project NOVA.",
        lifespan=lifespan,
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

    return app


# Default app instance
app = create_app()
