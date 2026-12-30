from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response

from app.common.contracts import IdempotencyKey, Identifier
from app.core.dependencies import DB, Role, User, require
from app.core.http import Page, Result, error_responses, ok

from . import exports, service, shares
from .map_router import router as map_router
from .reviews import ReviewService
from .schemas import (
    Contact,
    ContactInput,
    DriverReviews,
    ExportQuery,
    PublicTrip,
    ReviewInput,
    ReviewQuery,
    ReviewReceipt,
    ShareInfo,
    ShareLink,
)

access = Depends(require(Role.PASSENGER))
public_router = APIRouter(tags=["受限行程分享"])
router = APIRouter(tags=["乘客业务"])
router.include_router(map_router)
ContactId = Annotated[str, Path(pattern=r"^[1-9][0-9]{0,19}$")]


@router.get(
    "/me/contacts",
    response_model=Result[list[Contact]],
    summary="我的紧急联系人",
    responses=error_responses(401, 403, 503),
)
def contacts(request: Request, db: DB, account=access):
    return ok(request, service.list_contacts(db, account.id))


@router.post(
    "/me/contacts",
    response_model=Result[Contact],
    summary="新增紧急联系人",
    status_code=201,
    responses=error_responses(401, 403, 422, 503),
)
def create_contact(request: Request, db: DB, body: ContactInput, account=access):
    return ok(request, service.create_contact(db, account.id, body))


@router.patch(
    "/me/contacts/{id}",
    response_model=Result[Contact],
    summary="编辑紧急联系人",
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
def edit_contact(request: Request, db: DB, id: ContactId, body: ContactInput, account=access):
    return ok(request, service.edit_contact(db, account.id, id, body))


@router.delete(
    "/me/contacts/{id}",
    response_model=Result[bool],
    summary="删除紧急联系人",
    responses=error_responses(401, 403, 404, 422, 503),
)
def delete_contact(request: Request, db: DB, id: ContactId, account=access):
    return ok(request, service.delete_contact(db, account.id, id))


@router.post(
    "/orders/{id}/reviews",
    response_model=Result[ReviewReceipt],
    status_code=201,
    summary="乘客评价本人已完成的订单",
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
def submit_review(
    request: Request,
    db: DB,
    user: User,
    id: Identifier,
    body: ReviewInput,
    key: Annotated[IdempotencyKey, Header(alias="Idempotency-Key")],
):
    require(Role.PASSENGER)(user)
    return ok(request, ReviewService.submit(db, user, id, body, key))


@router.get(
    "/drivers/me/reviews",
    response_model=Result[DriverReviews],
    summary="司机本人收到的评价与全量平均分",
    responses=error_responses(401, 403, 404, 422, 503),
)
def driver_reviews(request: Request, db: DB, user: User, query: Annotated[ReviewQuery, Query()]):
    require(Role.DRIVER)(user)
    return ok(request, ReviewService.list_for_driver(db, user, query))


@router.get(
    "/orders/export",
    summary="按当前筛选导出本人行程（最多 1000 条）",
    response_class=Response,
    responses={
        **error_responses(422, 503),
        200: {
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in ("text/csv", "application/pdf")
            }
        },
    },
)
def export_orders(db: DB, user: User, filters: Annotated[ExportQuery, Query()]):
    require(Role.PASSENGER)(user)
    return Response(
        content=exports.export_orders(db, user, filters),
        media_type="application/pdf" if filters.format == "pdf" else "text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="my-trips.{filters.format}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/orders/{id}/shares",
    status_code=201,
    summary="生成本人行程的 24 小时受限链接",
    response_model=Result[ShareLink],
    responses=error_responses(404, 409, 422, 503),
)
def create_share(
    request: Request,
    db: DB,
    user: User,
    id: Identifier,
    key: Annotated[IdempotencyKey, Header(alias="Idempotency-Key")],
):
    require(Role.PASSENGER)(user)
    return ok(request, shares.create(db, user, id, key))


@router.get(
    "/orders/{id}/shares",
    summary="查询本人订单有效分享以便撤销，不回传链接",
    response_model=Result[Page[ShareInfo]],
    responses=error_responses(404, 422),
)
def active_shares(
    request: Request,
    db: DB,
    user: User,
    id: Identifier,
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
):
    require(Role.PASSENGER)(user)
    return ok(request, shares.active(db, user, id, page))


@router.delete(
    "/orders/{id}/shares/{share_id}",
    summary="撤销本人订单分享",
    response_model=Result[bool],
    responses=error_responses(404, 422),
)
def revoke_share(request: Request, db: DB, user: User, id: Identifier, share_id: Identifier):
    require(Role.PASSENGER)(user)
    return ok(request, shares.revoke(db, user, id, share_id))


@public_router.get(
    "/shares/{token}",
    summary="凭有效链接查看脱敏行程进度",
    response_model=Result[PublicTrip],
    responses=error_responses(404, 422),
)
def public_share(request: Request, db: DB, token: str):
    return ok(request, shares.public_trip(db, token))
