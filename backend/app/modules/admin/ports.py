"""C01 admin-side service contracts consumed by B/D: rule catalog and tickets."""

from datetime import datetime
from typing import Protocol

from sqlalchemy.orm import Session

from app.modules.order.ports import Actor, PricingSnapshot

from .schemas import (
    AppendTicketEventRequest,
    CreateTicketRequest,
    PromotionSnapshot,
    ResolveTicketRequest,
    TicketDTO,
    TicketEventDTO,
    VehicleTypeDTO,
)


class RuleCatalogService(Protocol):
    """Read-only catalog for quotes; order locking and quota accounting belong to D."""

    def vehicle_types(self, db: Session) -> list[VehicleTypeDTO]: ...
    def pricing_at(
        self, db: Session, vehicle_type_id: str, departure_at: datetime
    ) -> PricingSnapshot: ...
    def pricing_version(self, db: Session, pricing_rule_id: str) -> PricingSnapshot: ...
    def promotion_version(self, db: Session, promotion_version_id: str) -> PromotionSnapshot: ...


class TicketService(Protocol):
    """Tickets keep original content and evidence; refunds and trip termination call D."""

    def create(self, db: Session, actor: Actor, request: CreateTicketRequest) -> TicketDTO: ...
    def append(
        self, db: Session, actor: Actor, ticket_id: str, request: AppendTicketEventRequest
    ) -> TicketEventDTO: ...
    def resolve(
        self,
        db: Session,
        actor: Actor,
        ticket_id: str,
        request: ResolveTicketRequest,
        key: str,
    ) -> TicketDTO: ...
