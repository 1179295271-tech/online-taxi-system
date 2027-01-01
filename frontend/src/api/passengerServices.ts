import { downloadTrips, get, post, remove, type Types } from "./http";
import type { OrderFilters } from "./order";
import type { operations } from "../types/api";

type ExportParams =
  operations["export_orders_api_v1_orders_export_get"]["parameters"]["query"];
export type ExportFormat = ExportParams["format"];

export const exportTrips = (
  { order_type, status, from, to, mode }: OrderFilters,
  format: ExportFormat,
) =>
  downloadTrips({
    format,
    order_type,
    status,
    from,
    to,
    mode,
  } satisfies ExportParams);

const path = (orderId: string) =>
  `/orders/${encodeURIComponent(orderId)}/shares`;
export const createShare = (orderId: string, key: string) =>
  post<Types["ShareLink"]>(path(orderId), undefined, key);
export const activeShares = (orderId: string, page: number) =>
  get<Types["Page_ShareInfo_"]>(path(orderId), { page });
export const revokeShare = (orderId: string, id: string) =>
  remove<boolean>(path(orderId) + "/" + encodeURIComponent(id));
export const publicTrip = (token: string) =>
  get<Types["PublicTrip"]>("/shares/" + encodeURIComponent(token));

export const listTickets = (
  page: number,
  order_id?: string,
  status?: Types["TicketStatus"],
) => get<Types["Page_TicketDTO_"]>("/tickets", { page, order_id, status });
export const createTicket = (body: Types["CreateTicketRequest"]) =>
  post<Types["TicketDTO"]>("/tickets", body);
export const getTicket = (id: string) =>
  get<Types["TicketDTO"]>("/tickets/" + encodeURIComponent(id));
export const appendTicket = (
  id: string,
  body: Types["AppendTicketEventRequest"],
) =>
  post<Types["TicketEventDTO"]>(
    "/tickets/" + encodeURIComponent(id) + "/events",
    body,
  );
