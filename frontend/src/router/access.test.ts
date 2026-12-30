import { it, expect } from "vitest";
import { redirect } from "./access";
it("guests sign in first", () => {
  expect(redirect(undefined, "/admin")).toBe("/login");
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
it("allows guests to register and sends authenticated users home", () => {
  expect(redirect(undefined, "/register")).toBe(true);
  expect(redirect("DRIVER", "/register")).toBe("/driver");
});
