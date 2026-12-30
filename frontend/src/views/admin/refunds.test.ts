import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope } from "vue";
import type { Types } from "../../api/http";
import {
  adminOrders,
  adminTickets,
  createRefund,
  getRefund,
  ticketDetail,
} from "../../api/admin";
import { useRefundDesk, validRefundForm } from "./useRefundDesk";

vi.mock("../../api/admin", () => ({
  adminOrders: vi.fn(),
  adminTickets: vi.fn(),
  createRefund: vi.fn(),
  getRefund: vi.fn(),
  ticketDetail: vi.fn(),
}));
vi.mock("../../api/http", () => ({}));

const ticket: Types["TicketDTO"] = {
  id: "123",
  order_id: "42",
  ticket_type: "COMPLAINT",
  status: "RESOLVED",
  content: "司机绕路",
  evidence_file_ids: [],
  result: "核实属实，按规则处理",
  handler_id: "1",
  created_at: "2027-01-02T10:00:00+08:00",
  events: [],
};
const order: Types["AdminOrderDTO"] = {
  id: "42",
  order_no: "R-42",
  order_type: "IMMEDIATE",
  status: "COMPLETED",
  display_status: "已完成",
  version: 6,
  vehicle_type_id: "1",
  passenger_id: "5",
  passenger_name: "乘客",
  driver_id: null,
  driver_name: null,
  vehicle_plate: null,
  created_at: "2027-01-02T10:00:00+08:00",
  appointment_at: null,
  accepted_at: null,
  ended_at: null,
  paid_at: null,
  estimated_fare: "8.00",
  actual_fare: "32.60",
  billing_status: "FROZEN",
  billing_review_reason: null,
  payment_status: "SUCCEEDED",
  payment_id: "77",
  open_tickets: 0,
  status_history: [],
};
const unknownRefund: Types["RefundDTO"] = {
  id: "500",
  payment_id: "77",
  order_id: "42",
  ticket_id: "123",
  amount: "3.00",
  status: "UNKNOWN",
  provider_ref: null,
  confirmed_at: null,
  created_at: "2027-01-02T10:30:00+08:00",
  updated_at: "2027-01-02T10:30:00+08:00",
  last_error: null,
};
const confirmed: Types["RefundDTO"] = {
  ...unknownRefund,
  status: "CONFIRMED",
  provider_ref: "REF-1",
  confirmed_at: "2027-01-02T11:00:00+08:00",
  updated_at: "2027-01-02T11:00:00+08:00",
};
const form = {
  ticket_id: "123",
  payment_id: "77",
  amount: "3.00",
  reason: "核实工单后退款",
};
let scope: ReturnType<typeof effectScope>;
const desk = () => scope.run(() => useRefundDesk())!;

beforeEach(() => {
  scope = effectScope();
});
afterEach(() => {
  scope.stop();
  vi.resetAllMocks();
});

it("退款表单校验编号、金额与原因", () => {
  expect(validRefundForm(form)).toBe("");
  expect(validRefundForm({ ...form, ticket_id: "12a" })).toContain("工单编号");
  expect(validRefundForm({ ...form, payment_id: "" })).toContain("支付编号");
  for (const amount of ["0.00", "3", "-1.00", "3.0", "abc"])
    expect(validRefundForm({ ...form, amount })).toContain("退款金额");
  expect(validRefundForm({ ...form, reason: "  " })).toContain("退款原因");
  expect(validRefundForm({ ...form, reason: "字".repeat(201) })).toContain(
    "200",
  );
});

it("选择已结单工单后读取工单与订单支付信息，并列出待选工单", async () => {
  vi.mocked(adminTickets).mockResolvedValueOnce({
    items: [ticket],
    page: 1,
    page_size: 50,
    total: 1,
  });
  vi.mocked(ticketDetail).mockResolvedValueOnce(ticket);
  vi.mocked(adminOrders).mockResolvedValueOnce({
    items: [order],
    page: 1,
    page_size: 20,
    total: 1,
  });
  const state = desk();
  await state.loadTickets();
  expect(adminTickets).toHaveBeenCalledWith({
    status: "RESOLVED",
    page_size: 50,
  });
  expect(state.tickets.value).toEqual([ticket]);
  await state.selectTicket("123");
  expect(ticketDetail).toHaveBeenCalledWith("123");
  expect(adminOrders).toHaveBeenCalledWith({ order_id: "42" });
  expect(state.ticket.value).toEqual(ticket);
  expect(state.order.value).toEqual(order);
  vi.mocked(ticketDetail).mockRejectedValueOnce(new Error("not found"));
  await state.selectTicket("999");
  expect(state.ticket.value).toBeUndefined();
  expect(state.error.value).toContain("工单");
});

it("退款提交沿用原请求键重试未确认的结果，内容变化才换新键", async () => {
  const state = desk();
  vi.mocked(createRefund)
    .mockRejectedValueOnce(new Error("timeout"))
    .mockRejectedValueOnce(new Error("timeout"))
    .mockResolvedValueOnce(unknownRefund)
    .mockResolvedValueOnce(confirmed);
  await state.submit(form);
  expect(state.error.value).toContain("未确认");
  const firstKey = vi.mocked(createRefund).mock.calls[0][1];
  expect(vi.mocked(createRefund).mock.calls[0][0]).toEqual(form);
  await state.submit(form);
  expect(vi.mocked(createRefund).mock.calls[1][1]).toBe(firstKey);
  await state.submit({ ...form, reason: "改了原因" });
  const thirdKey = vi.mocked(createRefund).mock.calls[2][1];
  expect(thirdKey).not.toBe(firstKey);
  expect(state.refund.value).toEqual(unknownRefund);
  expect(state.notice.value).toContain("待核实");
  // 成功后待重试键清空：新内容使用新键
  await state.submit({ ...form, reason: "另一次退款" });
  expect(vi.mocked(createRefund).mock.calls[3][1]).not.toBe(thirdKey);
  expect(state.notice.value).toContain("已确认");
});

it("服务端明确拒绝（4xx）时展示原因并清空待重试键", async () => {
  const state = desk();
  vi.mocked(createRefund).mockRejectedValueOnce({
    isAxiosError: true,
    response: {
      status: 409,
      data: {
        error: {
          code: "STATE_CONFLICT",
          message: "工单不能退款",
          details: null,
        },
      },
    },
  });
  await state.submit(form);
  expect(state.error.value).toContain("工单不能退款");
  vi.mocked(createRefund).mockResolvedValueOnce(confirmed);
  await state.submit(form);
  expect(vi.mocked(createRefund).mock.calls[1][1]).not.toBe(
    vi.mocked(createRefund).mock.calls[0][1],
  );
  expect(state.refund.value).toEqual(confirmed);
});

it("待核实退款按编号刷新，以服务端核实结果为准", async () => {
  const state = desk();
  vi.mocked(createRefund).mockResolvedValueOnce(unknownRefund);
  vi.mocked(getRefund).mockResolvedValueOnce(confirmed);
  await state.submit(form);
  expect(state.refund.value?.status).toBe("UNKNOWN");
  expect(state.notice.value).toContain("待核实");
  await state.refreshRefund();
  expect(getRefund).toHaveBeenCalledWith("500");
  expect(state.refund.value).toEqual(confirmed);
  await state.refreshRefund("501");
  expect(getRefund).toHaveBeenCalledWith("501");
  await state.refreshRefund("  ");
  expect(getRefund).toHaveBeenCalledTimes(2);
});
