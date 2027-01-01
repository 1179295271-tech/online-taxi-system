from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.common.contracts import ContractModel, Identifier
from app.core.http import Page
from app.modules.order.schemas import OrderStatus, OrderType


class Contact(BaseModel):
    id: str
    name: str
    phone: str


class ContactInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^1[0-9]{10}$")]


class ReviewInput(ContractModel):
    score: Annotated[int, Field(strict=True, ge=1, le=5)]
    content: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None

    @field_validator("content")
    @classmethod
    def blank_is_absent(cls, value: str | None) -> str | None:
        return value or None


class ReviewReceipt(ContractModel):
    review_id: Identifier


class ReviewQuery(ContractModel):
    mode: Literal["REAL", "SIMULATION", "ALL"] = "REAL"
    page: int = Field(default=1, ge=1, le=2_147_483_647)
    page_size: int = Field(default=20, ge=1, le=100)


class DriverReview(ContractModel):
    """司机可见投影，不含乘客和订单标识。"""

    review_id: Identifier
    score: int = Field(ge=1, le=5)
    content: str | None
    created_at: AwareDatetime


class DriverReviews(Page[DriverReview]):
    """全部有效评价的等权算术平均，提交事务生效。无评价时分数与更新时间为空。"""

    average_score: str | None
    rating_updated_at: AwareDatetime | None
    rating_version: Literal["mean-v1"] = "mean-v1"


class ShareInfo(ContractModel):
    share_id: Identifier
    created_at: AwareDatetime
    expires_at: AwareDatetime


class ShareLink(ShareInfo):
    url: str = Field(pattern=r"^/share#[A-Za-z0-9_-]{43}$")


class PublicTrip(ContractModel):
    status: OrderStatus
    order_type: OrderType
    created_at: AwareDatetime
    appointment_at: AwareDatetime | None
    started_at: AwareDatetime | None
    ended_at: AwareDatetime | None
    expires_at: AwareDatetime
    simulated: bool


class ExportQuery(ContractModel):
    mode: Literal["REAL", "SIMULATION", "ALL"] = "REAL"
    format: Literal["csv", "pdf"]
    status: OrderStatus | None = None
    order_type: OrderType | None = None
    from_at: AwareDatetime | None = Field(None, alias="from")
    to_at: AwareDatetime | None = Field(None, alias="to")
