import { get, post, type Types } from "./http";
export const overview = () => get<Types["Overview"]>("/admin/overview");

export type AdminOrderFilters = {
  from?: string;
  to?: string;
  status?: Types["OrderStatus"];
  order_type?: Types["OrderType"];
  order_no?: string;
  order_id?: string;
  abnormal?: boolean;
  page?: number;
  page_size?: number;
};
export const adminOrders = (filters: AdminOrderFilters = {}) =>
  get<Types["Page_AdminOrderDTO_"]>("/admin/orders", filters);

export type AdminReportFilters = {
  from: string;
  to: string;
  vehicle_type_id?: string;
};
export const adminReport = (filters: AdminReportFilters) =>
  get<Types["AdminReportDTO"]>("/admin/reports", filters);

export const adminVehicleTypes = (page = 1, page_size = 100) =>
  get<Types["Page_VehicleTypeDTO_"]>("/admin/vehicle-types", {
    page,
    page_size,
  });

export type AdminTicketFilters = {
  order_id?: string;
  ticket_type?: Types["TicketType"];
  status?: Types["TicketStatus"];
  page?: number;
  page_size?: number;
};
export const adminTickets = (filters: AdminTicketFilters = {}) =>
  get<Types["Page_TicketDTO_"]>("/admin/tickets", filters);
export const ticketDetail = (id: string) =>
  get<Types["TicketDTO"]>(`/tickets/${encodeURIComponent(id)}`);

// Persist the operation key through unknown outcomes; query the original refund ID.
export const createRefund = (body: Types["RefundRequest"], key: string) =>
  post<Types["RefundDTO"]>("/admin/refunds", body, key);
export const getRefund = (id: string) =>
  get<Types["RefundDTO"]>(`/admin/refunds/${encodeURIComponent(id)}`);
export const resolveTicket = (
  id: string,
  body: Types["ResolveTicketRequest"],
  key: string,
) =>
  post<Types["TicketDTO"]>(
    `/admin/tickets/${encodeURIComponent(id)}/resolve`,
    body,
    key,
  );
