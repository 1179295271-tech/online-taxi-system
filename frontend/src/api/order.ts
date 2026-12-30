import { get, post, type Types } from "./http";
export const createQuote = (body: Types["QuoteRequest"]) =>
  post<Types["QuoteDTO"]>("/quotes", body);
export const orders = (page = 1) =>
  get<Types["Page_OrderSummary_"]>("/orders", { page });

export type OrderFilters = {
  page?: number;
  page_size?: number;
  status?: Types["OrderStatus"];
  order_type?: Types["OrderType"];
  from?: string;
  to?: string;
};
export const listOrders = (filters: OrderFilters = {}) =>
  get<Types["Page_OrderSummary_"]>("/orders", filters);
export const getOrder = (id: string) =>
  get<Types["OrderDTO"]>(`/orders/${encodeURIComponent(id)}`);
// Keep this key from the first click until the outcome is known; retries reuse it.
export const createOrder = (body: Types["CreateOrderRequest"], key: string) =>
  post<Types["OrderDTO"]>("/orders", body, key);
export const cancelOrder = (
  id: string,
  body: Types["CancelOrderRequest"],
  key: string,
) =>
  post<Types["OrderDTO"]>(
    `/orders/${encodeURIComponent(id)}/cancel`,
    body,
    key,
  );
export const acceptOrder = (
  id: string,
  body: Types["AcceptOrderRequest"],
  key: string,
) =>
  post<Types["OrderDTO"]>(
    `/orders/${encodeURIComponent(id)}/accept`,
    body,
    key,
  );
