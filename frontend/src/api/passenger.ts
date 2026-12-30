import { get, post, patch, remove, type Types } from "./http";

export const contacts = () => get<Types["Contact"][]>("/me/contacts");
export const createContact = (body: Types["ContactInput"]) =>
  post<Types["Contact"]>("/me/contacts", body);
export const editContact = (id: string, body: Types["ContactInput"]) =>
  patch<Types["Contact"]>(`/me/contacts/${encodeURIComponent(id)}`, body);
export const deleteContact = (id: string) =>
  remove<boolean>(`/me/contacts/${encodeURIComponent(id)}`);

export const vehicleTypes = () =>
  get<Types["VehicleTypeDTO"][]>("/vehicle-types");

export function availableCoupons(params: {
  vehicle_type_id: string;
  fare: string;
  departure_at: string;
}) {
  return get<Types["AvailablePromotionDTO"][]>("/promotions", params);
}

export const submitReview = (
  orderId: string,
  body: Types["ReviewInput"],
  key: string,
) =>
  post<Types["ReviewReceipt"]>(
    `/orders/${encodeURIComponent(orderId)}/reviews`,
    body,
    key,
  );
