from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, Request

from app.common.contracts import IdempotencyKey, Identifier
from app.core.dependencies import DB, Role, User, require
from app.core.http import Result, error_responses, ok

from . import service
from .map_router import router as map_router
from .reviews import ReviewService
from .schemas import Contact, ContactInput, DriverReviews, ReviewInput, ReviewQuery, ReviewReceipt

access = Depends(require(Role.PASSENGER))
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
