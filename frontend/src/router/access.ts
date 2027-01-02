import type { Types } from "../api/http";
export const homes = {
  PASSENGER: "/passenger",
  DRIVER: "/driver",
  ADMIN: "/admin",
};
export const roleNames = { PASSENGER: "乘客", DRIVER: "司机", ADMIN: "管理员" };
export function redirect(
  role: Types["Role"] | undefined,
  path: string,
  passengerOnly = false,
) {
  if (path === "/share") return true;
  if (!role) return path === "/login" || path === "/register" ? true : "/login";
  if (passengerOnly) return role === "PASSENGER" || homes[role];
  if (
    path === homes[role] ||
    (role === "DRIVER" && /^\/driver\/simulation\/orders\/\d+$/.test(path)) ||
    (role === "DRIVER" &&
      [
        "/driver/trip",
        "/driver/income",
        "/driver/reviews",
        "/driver/lost-items",
        "/driver/simulation",
      ].includes(path)) ||
    (role === "ADMIN" &&
      [
        "/admin/orders",
        "/admin/reports",
        "/admin/refunds",
        "/admin/algorithm-runs",
      ].includes(path)) ||
    path === "/profile" ||
    (path === "/orders" && role !== "ADMIN")
  )
    return true;
  return homes[role];
}
