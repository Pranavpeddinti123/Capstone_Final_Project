from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import Base
from app.db.repositories import ScenarioRepository
from app.db.session import create_database_engine


def _error_payload(
    request: Request,
    *,
    code: str,
    message: str,
    field_path: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    error: dict[str, Any] = {
        "code": code,
        "message": message,
        "correlationId": request.headers.get("x-correlation-id", str(uuid4())),
    }
    if field_path is not None:
        error["field"] = field_path
    if details:
        error["details"] = details
    return {"error": error}


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings()
    app = FastAPI(title=resolved.app_name, version="0.1.0")
    app.state.settings = resolved
    engine = create_database_engine(resolved)
    Base.metadata.create_all(engine)
    app.state.scenarios = ScenarioRepository(engine)

    from app.api.scenarios import router as scenarios_router
    from app.api.workflows import router as workflows_router

    app.include_router(scenarios_router)
    app.include_router(workflows_router)

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ready", "version": app.version}

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(
                request,
                code=exc.code,
                message=exc.message,
                field_path=exc.field_path,
                details=exc.details,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = exc.errors()
        first = errors[0]
        raw_message = str(first.get("ctx", {}).get("error", first["msg"]))
        code = "validation_error"
        field_path = ".".join(str(part) for part in first["loc"] if part != "body")
        if "invalid_operation_sequence" in raw_message:
            code = "invalid_operation_sequence"
            job_index = next((part for part in first["loc"] if isinstance(part, int)), 0)
            field_path = f"jobs.{job_index}.operations"
        return JSONResponse(
            status_code=422,
            content=_error_payload(
                request,
                code=code,
                message=raw_message,
                field_path=field_path,
                details={
                    "errors": [
                        {"type": item["type"], "loc": list(item["loc"]), "msg": item["msg"]}
                        for item in errors
                    ]
                },
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return JSONResponse(
                status_code=404,
                content=_error_payload(request, code="not_found", message="Route not found"),
            )
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(request, code="http_error", message=str(exc.detail)),
        )

    return app


app = create_app()
