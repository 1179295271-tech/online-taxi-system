import { afterEach, expect, it, vi } from "vitest";
import { get, post } from "./http";
import { createRefund, getRefund, resolveTicket } from "./admin";

vi.mock("./http", () => ({ get: vi.fn(), post: vi.fn() }));
afterEach(() => vi.resetAllMocks());

it("D08 退款保留金额、工单和原键，未知结果查询原记录", async () => {
  const body = {
    ticket_id: "9007199254740993",
    payment_id: "9007199254740994",
    amount: "3.00",
    reason: "工单核实退款",
  };
  const row = { id: "9007199254740995", status: "UNKNOWN" };
  vi.mocked(post).mockResolvedValue(row);
  expect(await createRefund(body, "original-key")).toBe(row);
  await createRefund(body, "original-key");
  expect(post).toHaveBeenLastCalledWith("/admin/refunds", body, "original-key");
  vi.mocked(get).mockResolvedValue({ ...row, status: "CONFIRMED" });
  expect((await getRefund(row.id)).status).toBe("CONFIRMED");
  expect(get).toHaveBeenCalledWith("/admin/refunds/9007199254740995");
  expect(post).toHaveBeenCalledTimes(2);
});

it("D08 异常终止携带工单预期状态和幂等键，核查结果交给页面", async () => {
  const body = {
    expected_status: "PROCESSING" as const,
    decision: "RESOLVED" as const,
    reason: "批准终止",
  };
  const error = { error: { code: "BILLING_REVIEW_REQUIRED" } };
  vi.mocked(post).mockRejectedValue(error);
  await expect(
    resolveTicket("9007199254740993", body, "terminate-key"),
  ).rejects.toBe(error);
  expect(post).toHaveBeenCalledWith(
    "/admin/tickets/9007199254740993/resolve",
    body,
    "terminate-key",
  );
});
