import { get, type Types } from "./http";
export const contacts = () => get<Types["Contact"][]>("/me/contacts");
