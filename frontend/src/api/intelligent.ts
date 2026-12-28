import { get, type Types } from "./http";
export const preview = (origin: Types["Place"], destination: Types["Place"]) =>
  get<Types["Preview"]>("/demo/route", { origin, destination });
