"""FastAPI app and router wiring (API_SPEC 10장).

Run: `.venv/bin/python -m uvicorn backend.main:app` (uvicorn is not a project dependency yet).
Routers so far: admin (P-03). P-01·P-02 add theirs with one `include_router` line each.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.api import admin
from backend.db.session import DEFAULT_DB_PATH, make_engine
from backend.services.contracts import ErrorCode, ServiceError
from backend.services.demo_settings import PROJECT_ROOT

# API_SPEC 2.2. Codes not listed are business-state conflicts (409).
HTTP_STATUS = {
    ErrorCode.INVALID_PARAMETER: 400,
    ErrorCode.UNAUTHENTICATED: 401,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.DRAFT_EXPIRED: 410,
    ErrorCode.LLM_UNAVAILABLE: 502,
}


async def _service_error(_request: Request, error: ServiceError) -> JSONResponse:
    return JSONResponse({"error": error.error}, status_code=HTTP_STATUS.get(error.error["code"], 409))


async def _validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
    fields = [".".join(str(part) for part in item["loc"]) for item in error.errors()]
    return JSONResponse({"error": {"code": ErrorCode.INVALID_PARAMETER, "message": "요청 형식이 올바르지 않습니다.",
                                   "details": {"fields": fields}}}, status_code=400)


def create_app(*, db_path: Path = DEFAULT_DB_PATH, root: Path = PROJECT_ROOT) -> FastAPI:
    """`root` holds `.env`, `var/demo_settings.json` and `logs/`; tests pass a temporary folder."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        app.state.engine.dispose()

    app = FastAPI(title="campus-ai-agent", lifespan=lifespan)
    app.state.db_path = Path(db_path)
    app.state.root = Path(root)
    app.state.engine = make_engine(app.state.db_path)
    app.add_exception_handler(ServiceError, _service_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.include_router(admin.router)
    return app


app = create_app()
