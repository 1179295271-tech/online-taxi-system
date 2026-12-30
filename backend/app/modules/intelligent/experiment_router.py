from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request

from app.common.contracts import IdempotencyKey, Identifier
from app.core.dependencies import DB, Role, require
from app.core.http import Page, Result, error_responses, ok

from . import experiments
from .experiment_schemas import (
    CreateExperiment,
    ExperimentDetail,
    ExperimentReceipt,
    ExperimentStatus,
    ExperimentSummary,
    ExperimentType,
)

router = APIRouter(tags=["算法实验"], dependencies=[Depends(require(Role.ADMIN))])
admin_access = Depends(require(Role.ADMIN))


@router.post(
    "/admin/algorithm-runs",
    status_code=202,
    response_model=Result[ExperimentReceipt],
    responses=error_responses(409, 422, 503),
    summary="登记离线实验，返回任务编号",
)
def create(
    request: Request,
    db: DB,
    body: CreateExperiment,
    key: Annotated[IdempotencyKey, Header(alias="Idempotency-Key")],
    admin=admin_access,
):
    return ok(request, experiments.create(db, admin.id, body, key))


@router.get(
    "/admin/algorithm-runs",
    response_model=Result[Page[ExperimentSummary]],
    responses=error_responses(422),
    summary="分页查询实验任务",
)
def listing(
    request: Request,
    db: DB,
    type: ExperimentType | None = None,
    status: ExperimentStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return ok(request, experiments.listing(db, type, status, page, page_size))


@router.get(
    "/admin/algorithm-runs/{id}",
    response_model=Result[ExperimentDetail],
    responses=error_responses(404, 422, 503),
    summary="查询实验配置、指标与分页逐行产物",
)
def detail(
    request: Request,
    db: DB,
    id: Identifier,
    artifact: Annotated[str | None, Query(max_length=80, pattern=r"^[a-z0-9-]+\.jsonl$")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    return ok(request, experiments.detail(db, id, artifact, offset, limit))
