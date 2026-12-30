"""DataX API."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app import web
from app.api import (anomalies, dashboard, datasets, diagnostics, drift, pipeline, profiling, quality, repairs,
                     reports, session)
from app.core.config import get_settings
from app.core.errors import DataXError
from app.database.session import SessionLocal, create_tables
from app.services import session_service
from app.services.analysis_service import recover_interrupted

logging.basicConfig(level=logging.INFO)
settings = get_settings()
MULTIPART_OVERHEAD = 64 * 1024


class BodyLimit:
    """Refuse oversized requests from their declared length, before any of the body is buffered."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in ("POST", "PUT", "PATCH"):
            headers = dict(scope["headers"])
            length = headers.get(b"content-length")
            if length is None and b"transfer-encoding" in headers:
                response = JSONResponse({"detail": "A Content-Length header is required."}, 411)
                return await response(scope, receive, send)
            if length and int(length) > settings.max_upload_bytes + MULTIPART_OVERHEAD:
                response = JSONResponse(
                    {"detail": f"The file is larger than the {settings.max_upload_mb} MB limit."}, 413)
                return await response(scope, receive, send)
        await self.app(scope, receive, send)


@asynccontextmanager
async def lifespan(_: FastAPI):
    create_tables()
    recover_interrupted()
    with SessionLocal() as db:
        session_service.remove_expired(db)
    yield


app = FastAPI(title="DataX API", version="1.0.0", lifespan=lifespan,
              docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json",
              description="Data quality monitoring, anomaly detection and pipeline failure-risk estimation.")
app.add_middleware(BodyLimit)
app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_methods=["*"],
                   allow_headers=["Authorization", "Content-Type"], expose_headers=["Content-Disposition"])


@app.exception_handler(DataXError)
async def domain_error(_: Request, exc: DataXError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    """One readable sentence per problem. Submitted values are not echoed back."""
    messages = []
    for error in exc.errors():
        field = ".".join(str(p) for p in error["loc"] if p not in ("body", "query", "path"))
        message = error["msg"].removeprefix("Value error, ")
        messages.append(f"{field.replace('_', ' ')}: {message}" if field else message)
    return JSONResponse({"detail": "; ".join(messages)}, 422)


@app.get("/api/health", tags=["health"])
def health() -> dict:
    return {"status": "ok"}


for module in (session, dashboard, datasets, profiling, quality, anomalies, drift, diagnostics, repairs, pipeline,
               reports):
    app.include_router(module.router, prefix="/api")

if settings.web_dir:  # last, because it answers every address the API does not
    web.serve(app, settings.web_dir)
