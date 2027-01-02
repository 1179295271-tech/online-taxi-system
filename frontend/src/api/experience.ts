import { get, post, remove, type Types } from "./http";
import type { Point } from "../types/passenger";
export const guidance = (id: string, scenarioId?: string) =>
  get<Types["LiveGuidance"]>(
    `/orders/${encodeURIComponent(id)}/guidance`,
    scenarioId ? { scenario_id: scenarioId } : undefined,
  );
export const messages = (id: string, after = "0") =>
  get<Types["MessageDTO"][]>(`/orders/${encodeURIComponent(id)}/messages`, {
    after,
  });
export const sendMessage = (id: string, content: string, key: string) =>
  post<Types["MessageDTO"]>(
    `/orders/${encodeURIComponent(id)}/messages`,
    { content },
    key,
  );
export const savedPlaces = () => get<Types["SavedPlaceDTO"][]>("/me/places");
export const latestDropoff = () =>
  get<Types["PassengerDropoff"] | null>("/me/latest-dropoff");
export const savePlace = (body: Types["SavedPlaceInput"]) =>
  post<Types["SavedPlaceDTO"]>("/me/places", body);
export const deletePlace = (id: string) =>
  remove<boolean>("/me/places/" + encodeURIComponent(id));
export const convertPosition = (p: Point) =>
  get<Types["MapPoint"]>("/map/coordinates", {
    longitude: p.longitude,
    latitude: p.latitude,
    coord_system: p.coord_system,
  });
export const uploadPosition = (body: Types["LocationUploadRequest"]) =>
  post<Types["LocationAcceptedDTO"]>("/drivers/me/locations", body);
export const dispatchPreference = () =>
  get<Types["DispatchPreference"]>("/drivers/me/dispatch-preference");
export const setDispatchPreference = (
  mode: Types["DispatchPreference"]["mode"],
) =>
  post<Types["DispatchPreference"]>("/drivers/me/dispatch-preference", {
    mode,
  });
