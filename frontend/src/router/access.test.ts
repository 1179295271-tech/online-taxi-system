import { it, expect } from "vitest";
import { redirect } from "./access";
it("guests sign in first", () => {
  expect(redirect(undefined, "/admin")).toBe("/login");
});
it("默认角色首页保持实际业务，独立模拟路由受角色保护", () => {
  expect(redirect("DRIVER", "/driver/simulation")).toBe(true);
  expect(redirect("PASSENGER", "/driver/simulation")).toBe("/passenger");
  expect(redirect("PASSENGER", "/passenger/simulation", true)).toBe(true);
  expect(redirect("DRIVER", "/passenger/simulation", true)).toBe("/driver");
});
it("keeps role workspaces separate", () => {
  expect(redirect("DRIVER", "/admin")).toBe("/driver");
  expect(redirect("ADMIN", "/orders")).toBe("/admin");
  expect(redirect("PASSENGER", "/orders")).toBe(true);
  expect(redirect("PASSENGER", "/login")).toBe("/passenger");
});
it("lets drivers open the fulfillment and income pages only", () => {
  expect(redirect("DRIVER", "/driver/trip")).toBe(true);
  expect(redirect("DRIVER", "/driver/income")).toBe(true);
  expect(redirect("PASSENGER", "/driver/trip")).toBe("/passenger");
  expect(redirect("ADMIN", "/driver/income")).toBe("/admin");
});
it("restricts the private review page to the driver", () => {
  expect(redirect("DRIVER", "/driver/reviews")).toBe(true);
  expect(redirect("PASSENGER", "/driver/reviews")).toBe("/passenger");
  expect(redirect("ADMIN", "/driver/reviews")).toBe("/admin");
  expect(redirect(undefined, "/driver/reviews")).toBe("/login");
});
it("lets only admins open monitoring and report pages", () => {
  expect(redirect("ADMIN", "/admin/orders")).toBe(true);
  expect(redirect("ADMIN", "/admin/reports")).toBe(true);
  expect(redirect("ADMIN", "/admin/refunds")).toBe(true);
  expect(redirect("DRIVER", "/admin/orders")).toBe("/driver");
  expect(redirect("PASSENGER", "/admin/reports")).toBe("/passenger");
  expect(redirect("PASSENGER", "/admin/refunds")).toBe("/passenger");
  expect(redirect(undefined, "/admin/orders")).toBe("/login");
});
it("allows guests to register and sends authenticated users home", () => {
  expect(redirect(undefined, "/register")).toBe(true);
  expect(redirect("DRIVER", "/register")).toBe("/driver");
});
it("allows only admins to open algorithm runs", () => {
  const path = "/admin/algorithm-runs";
  expect(redirect("ADMIN", path)).toBe(true);
  expect(redirect("DRIVER", path)).toBe("/driver");
  expect(redirect("PASSENGER", path)).toBe("/passenger");
  expect(redirect(undefined, path)).toBe("/login");
});
