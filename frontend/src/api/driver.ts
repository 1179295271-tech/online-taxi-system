import { get, post, type Types } from "./http";
export const driverInfo = () => get<Types["DriverProfileDTO"]>("/drivers/me");
export const setOnline = (body: Types["OnlineRequest"]) =>
  post<Types["OnlineStatusDTO"]>("/drivers/me/online", body);
export const hall = (page = 1, page_size = 20) =>
  get<Types["Page_HallOrderSummary_"]>("/drivers/me/hall", { page, page_size });
