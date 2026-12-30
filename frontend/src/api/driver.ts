import { get, type Types } from "./http";
export const driverInfo = () => get<Types["DriverProfileDTO"]>("/drivers/me");
