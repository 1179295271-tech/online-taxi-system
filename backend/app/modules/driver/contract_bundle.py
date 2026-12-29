"""Explicit C01 schemas for consumer fixtures, separate from implemented HTTP APIs."""

from app.modules.admin.schemas import (
    AppendTicketEventRequest,
    CreateTicketRequest,
    PromotionSnapshot,
    QualificationReviewCommand,
    QualificationReviewDTO,
    ResolveTicketRequest,
    TicketDTO,
    TicketEventDTO,
    VehicleTypeDTO,
)
from app.modules.driver.schemas import (
    DriverProfileDTO,
    LocationAcceptedDTO,
    LocationUploadRequest,
    MaterialReviewSummary,
    OnlineRequest,
    OnlineStatusDTO,
    QualificationSubmissionDTO,
    SubmitMaterialsRequest,
    VehicleInput,
    VehicleSummaryDTO,
)

CONTRACTS = {
    cls.__name__: cls
    for cls in (
        VehicleInput,
        SubmitMaterialsRequest,
        QualificationSubmissionDTO,
        VehicleSummaryDTO,
        MaterialReviewSummary,
        DriverProfileDTO,
        OnlineRequest,
        OnlineStatusDTO,
        LocationUploadRequest,
        LocationAcceptedDTO,
        QualificationReviewCommand,
        QualificationReviewDTO,
        TicketEventDTO,
        TicketDTO,
        CreateTicketRequest,
        AppendTicketEventRequest,
        ResolveTicketRequest,
        VehicleTypeDTO,
        PromotionSnapshot,
    )
}
