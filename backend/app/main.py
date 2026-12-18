import re
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.exceptions import HTTPException

from app.api.router import build_v1_router
from app.core.config import get_settings
from app.core.logging import configure_logging, request_id_context
from app.services.embedding_index import index_approved_documents


REQUESTS = Counter("api_requests_total", "API requests", ["method", "path", "status"])
LATENCY = Histogram("api_request_duration_seconds", "API request duration", ["method", "path"])


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        candidate = request.headers.get("X-Request-ID", "")
        request_id = candidate if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", candidate) else str(uuid.uuid4())
        request.state.request_id = request_id
        token = request_id_context.set(request_id)
        start = time.monotonic()
        try:
            response = await call_next(request)
        finally:
            request_id_context.reset(token)
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        response.headers["X-Request-ID"] = request_id
        LATENCY.labels(request.method, path).observe(time.monotonic() - start)
        REQUESTS.labels(request.method, path, str(response.status_code)).inc()
        return response


@asynccontextmanager
async def _lifespan(_: FastAPI):
    # Catch up on approvals that were not indexed, without delaying startup.
    threading.Thread(target=index_approved_documents, kwargs={"limit": 500}, daemon=True).start()
    yield


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(
        title="Electoral Information API",
        version="0.1.0",
        lifespan=_lifespan,
        docs_url="/docs" if settings.expose_ops else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.expose_ops else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.parsed_cors_origins(),
        allow_origin_regex=settings.cors_origin_regex or None,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware)
    app.include_router(build_v1_router())

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        if not settings.expose_ops:
            raise HTTPException(status_code=404, detail="Not found")
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        # Rate limiting and provider-busy errors carry a stable machine code
        # (RATE_LIMITED / PROVIDER_BUSY); every other HTTP error uses the generic
        # code so clients can tell "slow down" from "bad request".
        code = getattr(exc, "code", None) or (
            "HTTP_ERROR" if exc.status_code < 500 else "SERVICE_UNAVAILABLE"
        )
        return JSONResponse(
            {"error": {"code": code, "message": str(exc.detail), "details": None},
             "request_id": request.state.request_id},
            status_code=exc.status_code, headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(
            {"error": {"code": "VALIDATION_ERROR", "message": "Invalid request", "details": [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]},
             "request_id": request.state.request_id}, status_code=422,
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        import logging

        logging.getLogger(__name__).exception("Unhandled request error")
        return JSONResponse(
            {"error": {"code": "INTERNAL_ERROR", "message": "Internal server error", "details": None},
             "request_id": request.state.request_id}, status_code=500,
        )

    return app


app = create_app()
