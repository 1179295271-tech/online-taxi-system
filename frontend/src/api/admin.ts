import { get, post, type Types } from "./http";
export const overview = () => get<Types["Overview"]>("/admin/overview");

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
