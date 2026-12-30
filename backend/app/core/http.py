import logging
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, JsonValue
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

log = logging.getLogger("uvicorn.error")


class Result[T](BaseModel):
    data: T
    trace_id: str


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: JsonValue
    trace_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


def error_responses(*statuses: int) -> dict:
    from http import HTTPStatus

    return {
        status: {
            "model": ErrorResponse,
            # Keep the published API stable across Python versions.
            "description": {413: "Content Too Large", 422: "Unprocessable Content"}.get(
                status, HTTPStatus(status).phrase
            ),
            "headers": {
                "X-Trace-Id": {"schema": {"type": "string"}, "description": "与 error.trace_id 一致"},
                **(
                    {"Retry-After": {"schema": {"type": "integer"}, "description": "等待秒数"}}
                    if status == 429
                    else {}
                ),
            },
        }
        for status in statuses
    }


class BusinessError(Exception):
    def __init__(self, status: int, code: str, message: str, details: JsonValue = None):
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def ok(request: Request, data):
    return {"data": data, "trace_id": request.state.trace_id}


def failure(request, status, code, message, details=None):
    return JSONResponse(
        status_code=status,
        content=ErrorResponse(
            error=ErrorDetail(
                code=code, message=message, details=details, trace_id=request.state.trace_id
            )
        ).model_dump(mode="json"),
        headers={"X-Trace-Id": request.state.trace_id},
    )


def configure_http(app: FastAPI):
    @app.middleware("http")
    async def trace(request, call_next):
        start = perf_counter()
        request.state.trace_id = uuid4().hex
        response = await call_next(request)
        response.headers["X-Trace-Id"] = request.state.trace_id
        response.headers["Cache-Control"] = "no-store"
        log.info(
            "%s %s %s %.1fms trace=%s",
            request.method,
            getattr(request.scope.get("route"), "path", "-"),
            response.status_code,
            (perf_counter() - start) * 1000,
            request.state.trace_id,
        )
        return response

    @app.exception_handler(BusinessError)
    async def business(request, exc):
        response = failure(request, exc.status, exc.code, exc.message, exc.details)
        if exc.status == 429 and isinstance(exc.details, dict) and "retry_after_s" in exc.details:
            response.headers["Retry-After"] = str(exc.details["retry_after_s"])
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        fields = [list(e["loc"]) for e in exc.errors()]
        return failure(request, 422, "INVALID_ARGUMENT", "请检查输入字段", fields)

    @app.exception_handler(HTTPException)
    async def invalid_http(request, exc):
        if exc.status_code == 404:
            return failure(request, 404, "RESOURCE_NOT_FOUND", "资源不存在")
        return failure(request, exc.status_code, "HTTP_ERROR", "请求无法处理")

    @app.exception_handler(SQLAlchemyError)
    async def database(request, exc):
        log.error("Database failure %s trace=%s", type(exc).__name__, request.state.trace_id)
        return failure(request, 503, "DATABASE_UNAVAILABLE", "数据库暂不可用，请检查连接和迁移版本")

    @app.exception_handler(Exception)
    async def unexpected(request, exc):
        log.error("Unhandled %s trace=%s", type(exc).__name__, request.state.trace_id)
        return failure(request, 500, "INTERNAL_ERROR", "服务异常，请联系开发人员")
