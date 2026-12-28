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
