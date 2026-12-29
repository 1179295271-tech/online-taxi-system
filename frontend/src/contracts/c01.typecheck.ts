/** Compile-time consumer examples. Runtime business APIs are implemented in later tasks. */
import type { components } from "../types/c01";

type Contract = components["schemas"];

export const submitDriving: Contract["SubmitMaterialsRequest"] = {
  material_type: "DRIVING",
  file_id: "4002",
  vehicle: null,
};

export const submitVehicle: Contract["SubmitMaterialsRequest"] = {
  material_type: "VEHICLE",
  file_id: "4003",
  vehicle: { plate_no: "津A·TEST1", vehicle_type_id: "1" },
};

export const reviewApprove: Contract["QualificationReviewCommand"] = {
  submission_id: "501",
  version_no: 1,
  decision: "APPROVED",
  opinion: "材料清晰齐全",
};

export const onlineSwitch: Contract["OnlineRequest"] = {
  online: true,
  vehicle_id: "8",
};

export function ticketEvidence(ticket: Contract["TicketDTO"]) {
  return {
    ticketId: ticket.id,
    evidence: ticket.evidence_file_ids,
    lastEvent: ticket.events.at(-1)?.event_type ?? null,
    resolved: ticket.status === "RESOLVED",
  };
}

// @ts-expect-error IDs are strings even when the underlying database key is numeric.
const numericFileId: Contract["SubmitMaterialsRequest"]["file_id"] = 4002;
// @ts-expect-error Ticket status is a closed enum: OPEN, PROCESSING, RESOLVED.
const closedTicket: Contract["TicketDTO"]["status"] = "CLOSED";
// @ts-expect-error A vehicle input requires both plate_no and vehicle_type_id.
const plateOnlyVehicle: Contract["VehicleInput"] = { plate_no: "津A·TEST1" };
void numericFileId;
void closedTicket;
void plateOnlyVehicle;
