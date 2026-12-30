import { get, type Types } from "./http";
export const overview = () => get<Types["Overview"]>("/admin/overview");

export type AdminOrderFilters = {
  from?: string;
  to?: string;
  status?: Types["OrderStatus"];
  order_type?: Types["OrderType"];
  order_no?: string;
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
