import { get, post, type Types } from "./http";
export const driverInfo = () => get<Types["DriverProfileDTO"]>("/drivers/me");
export const driverWorkspace = () =>
  get<Types["DriverWorkspace"]>("/drivers/me/workspace");
export const setOnline = (body: Types["OnlineRequest"]) =>
  post<Types["OnlineStatusDTO"]>("/drivers/me/online", body);
export const hall = (page = 1, page_size = 20) =>
  get<Types["Page_HallOrderSummary_"]>("/drivers/me/hall", { page, page_size });

export type IncomeFilters = {
  mode?: "REAL" | "SIMULATION" | "ALL";
  from?: string;
  to?: string;
  page?: number;
  page_size?: number;
};
export const driverIncome = (filters: IncomeFilters = {}) =>
  get<Types["DriverIncomeDTO"]>("/drivers/me/income", filters);

export const driverReviews = (page = 1, mode: "REAL" | "SIMULATION" = "REAL") =>
  get<Types["DriverReviews"]>("/drivers/me/reviews", { page, mode });
