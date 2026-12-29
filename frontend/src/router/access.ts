import type { Types } from "../api/http";
export const homes = {
  PASSENGER: "/passenger",
  DRIVER: "/driver",
  ADMIN: "/admin",
};
export const roleNames = { PASSENGER: "乘客", DRIVER: "司机", ADMIN: "管理员" };
export function redirect(role: Types["Role"] | undefined, path: string) {
  if (!role) return path === "/login" || path === "/register" ? true : "/login";
  if (
    path === homes[role] ||
    path === "/profile" ||
    (path === "/orders" && role !== "ADMIN")
  )
    return true;
  return homes[role];
}
