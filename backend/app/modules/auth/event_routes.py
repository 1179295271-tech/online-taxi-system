import asyncio
from ipaddress import ip_address
from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.dependencies import DB
from app.core.http import BusinessError, Result, error_responses, ok

from .event_transport import Authenticate, DeliveryReceipt, NotifyEvent, SubscribeOrder, poll, publish

router = APIRouter(tags=["订单事件传输"])
service_bearer = HTTPBearer(auto_error=False, scheme_name="InternalEventService")
AUTH_TIMEOUT = 5
POLL_SECONDS = 1


def require_publisher(
    request: Request, credential: Annotated[HTTPAuthorizationCredentials | None, Depends(service_bearer)]
) -> None:
    try:
        local = request.client is not None and ip_address(request.client.host).is_loopback
    except ValueError:
        local = False
    if not local or any(
        name in request.headers for name in ("forwarded", "x-forwarded-for", "x-real-ip", "origin")
    ):
        raise BusinessError(403, "FORBIDDEN", "仅允许本机服务直接通知")
    secret = settings.internal_events_token
    if not secret or not secret.get_secret_value().strip():
        raise BusinessError(503, "PROVIDER_UNAVAILABLE", "内部事件凭据未配置")
    if not credential or not compare_digest(
        credential.credentials.encode(), secret.get_secret_value().encode()
    ):
        raise BusinessError(401, "INVALID_CREDENTIALS", "服务凭据无效")


@router.post(
    "/internal/events",
    response_model=Result[DeliveryReceipt],
    dependencies=[Depends(require_publisher)],
    responses=error_responses(401, 403, 404, 422, 503),
    summary="分发已提交的订单事件",
)
def internal_event(request: Request, db: DB, body: NotifyEvent):
    return ok(request, publish(db, body))


async def read_text(ws: WebSocket) -> str:
    message = await ws.receive()
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(message.get("code", 1000))
    text = message.get("text")
    if not text or len(text) > 4096:
        raise ValueError("invalid frame")
    return text


@router.websocket("/api/v1/ws")
async def order_updates(ws: WebSocket):
    origin = ws.headers.get("origin")
    origins = {settings.web_origin}
    if settings.app_env == "development":
        origins.update(("http://127.0.0.1:5173", "http://localhost:5173"))
    if (
        ws.scope["query_string"]
        or (origin and origin not in origins)
        or (settings.app_env == "production" and ws.url.scheme != "wss")
    ):
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        async with asyncio.timeout(AUTH_TIMEOUT):
            auth = Authenticate.model_validate_json(await read_text(ws))
            token = auth.access_token.get_secret_value()
            await run_in_threadpool(poll, token, None, None)
        await ws.send_json({"type": "authenticated"})
        order_id, cursor = None, None
        while True:
            try:
                frame = await asyncio.wait_for(read_text(ws), POLL_SECONDS)
            except TimeoutError:
                cursor, messages = await run_in_threadpool(poll, token, order_id, cursor)
            else:
                sub = SubscribeOrder.model_validate_json(frame)
                cursor, messages = await run_in_threadpool(poll, token, sub.order_id, None)
                order_id = sub.order_id
                await ws.send_json({"type": "subscribed", "order_id": order_id})
            for msg in messages:
                await ws.send_json(msg)
    except WebSocketDisconnect:
        return
    except TimeoutError:
        await ws.close(code=4401, reason="AUTH_TIMEOUT")
    except BusinessError as exc:
        await ws.close(code=4401 if exc.status == 401 else 4403, reason=exc.code)
    except ValueError:
        await ws.close(code=1008, reason="INVALID_MESSAGE")
    except SQLAlchemyError:
        await ws.close(code=1013, reason="DATABASE_UNAVAILABLE")
