import { get, post, type Types } from "./http";
export const createQuote = (body: Types["QuoteRequest"]) =>
  post<Types["QuoteDTO"]>("/quotes", body);
export const orders = (page = 1) =>
  get<Types["Page_OrderSummary_"]>("/orders", { page });
