import { get, type Types } from "./http";
export const overview = () => get<Types["Overview"]>("/admin/overview");
