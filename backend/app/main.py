from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import settings
from app.core.dependencies import DB
from app.core.http import Result, configure_http, error_responses, ok
from app.modules.admin import router as admin
from app.modules.auth import event_routes
from app.modules.auth import router as auth
from app.modules.driver import router as driver
from app.modules.intelligent import router as intelligent
from app.modules.intelligent.city_router import router as cities
from app.modules.intelligent.experiment_router import router as experiments
from app.modules.order import router as order
from app.modules.order.experience_router import router as experience
from app.modules.passenger import router as passenger

app = FastAPI(
    responses=error_responses(500, 503),
    title="网约车预约管理系统",
    version="0.1.0",
    description="仅展示已接通的接口。开发环境允许明确标记的教学报价创建测试订单，生产环境拒绝教学模拟报价。",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.web_origin],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    expose_headers=["X-Trace-Id"],
)
configure_http(app)
app.include_router(event_routes.router)
app.include_router(auth.router, prefix="/api/v1", responses=error_responses(401))
app.include_router(passenger.public_router, prefix="/api/v1")
# Register the static passenger /orders/export route before D03 /orders/{id}.
for module in (passenger, driver, admin, order):
    app.include_router(module.router, prefix="/api/v1", responses=error_responses(401, 403))
app.include_router(admin.catalog_router, prefix="/api/v1", responses=error_responses(401, 403))
app.include_router(admin.promotion_router, prefix="/api/v1", responses=error_responses(401, 403))
app.include_router(admin.ticket_router, prefix="/api/v1", responses=error_responses(401, 403))
app.include_router(experiments, prefix="/api/v1", responses=error_responses(401, 403))
app.include_router(
    experience, prefix="/api/v1", responses=error_responses(401, 403, 404, 409, 422, 429, 503)
)
if settings.app_env != "production":
    app.include_router(cities, prefix="/api/v1", responses=error_responses(401, 403, 404, 409, 422, 503))
    app.include_router(intelligent.router, prefix="/api/v1", responses=error_responses(401, 403, 422))


class Health(BaseModel):
    status: str
    demo: bool


@app.get(
    "/api/v1/health", response_model=Result[Health], tags=["公共服务"], summary="检查服务与数据库迁移"
)
def health(request: Request, db: DB):
    db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    return ok(request, Health(status="ok", demo=settings.app_env != "production"))


# OpenAPI HTTP paths cannot represent WebSocket upgrades. Export the registered route separately.
app.openapi()["x-websocket-paths"] = [str(app.url_path_for("order_updates"))]
