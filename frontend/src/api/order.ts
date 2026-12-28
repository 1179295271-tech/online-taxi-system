import { get, type Types } from "./http";
export const orders = (page = 1) =>
  get<Types["Page_OrderSummary_"]>("/orders", { page });
