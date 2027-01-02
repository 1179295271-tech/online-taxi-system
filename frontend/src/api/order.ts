import { get, post, type Types } from "./http";
export const createQuote = (
  body: Types["QuoteRequest"],
  provider: "SELF_DIJKSTRA" | "AMAP" = "SELF_DIJKSTRA",
) =>
  post<Types["QuoteDTO"]>(
    provider === "AMAP" ? "/quotes/driving" : "/quotes",
    body,
  );
export const orders = (page = 1) =>
  get<Types["Page_OrderSummary_"]>("/orders", { page });

export type OrderFilters = {
  mode?: "REAL" | "SIMULATION" | "ALL";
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

export const rejectOffer = (
  id: string,
  body: Types["RejectOfferRequest"],
  key: string,
) =>
  post<Types["OrderDTO"]>(
    `/offers/${encodeURIComponent(id)}/reject`,
    body,
    key,
  );

export const arriveOrder = (
  id: string,
  body: Types["OrderCommand"],
  key: string,
) =>
  post<Types["OrderDTO"]>(
    `/orders/${encodeURIComponent(id)}/arrive`,
    body,
    key,
  );
export const startOrder = (
  id: string,
  body: Types["StartOrderRequest"],
  key: string,
) =>
  post<Types["OrderDTO"]>(`/orders/${encodeURIComponent(id)}/start`, body, key);
// A 200 response may still be IN_TRIP/REVIEW_REQUIRED. Show the returned bill status.
export const endOrder = (
  id: string,
  body: Types["OrderCommand"],
  key: string,
) =>
  post<Types["OrderDTO"]>(`/orders/${encodeURIComponent(id)}/end`, body, key);

// Keep the operation key through an unknown outcome. Use getPayment for live status;
// reusing the creation key replays its original response, which can still be UNKNOWN.
export const createPayment = (
  id: string,
  body: Types["CreatePaymentRequest"],
  key: string,
) =>
  post<Types["PaymentDTO"]>(
    `/orders/${encodeURIComponent(id)}/payments`,
    body,
    key,
  );
export const getPayment = (id: string) =>
  get<Types["PaymentDTO"]>(`/payments/${encodeURIComponent(id)}`);
