import { get, post, patch, remove, type Types } from "./http";
import { orders } from "./order";

export const contacts = () => get<Types["Contact"][]>("/me/contacts");
export const createContact = (body: Types["ContactInput"]) =>
  post<Types["Contact"]>("/me/contacts", body);
export const editContact = (id: string, body: Types["ContactInput"]) =>
  patch<Types["Contact"]>(`/me/contacts/${encodeURIComponent(id)}`, body);
export const deleteContact = (id: string) =>
  remove<boolean>(`/me/contacts/${encodeURIComponent(id)}`);

// D03 提供详情前，只使用本人订单分页。查不到时不补造详情，也不尝试遍历其他页。
export async function passengerSummary(id: string, page: number) {
  if (!/^\d+$/.test(id)) return;
  const result = await orders(page);
  return result.items.find((order) => order.id === id);
}

export const vehicleTypes = () =>
  get<Types["VehicleTypeDTO"][]>("/vehicle-types");
