import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope } from "vue";
import type { Types } from "../../api/http";
import { adminOrders, adminReport } from "../../api/admin";
import {
  adminRange,
  defaultReportRange,
  useAdminOrders,
  useAdminReport,
} from "./useMonitor";

vi.mock("../../api/admin", () => ({
  adminOrders: vi.fn(),
  adminReport: vi.fn(),
}));
vi.mock("../../api/http", () => ({}));

let scope: ReturnType<typeof effectScope>;
beforeEach(() => {
  scope = effectScope();
});
afterEach(() => {
  scope.stop();
  vi.resetAllMocks();
});

it("日期区间按北京时间整日转为左闭右开", () => {
  expect(adminRange("2027-01-02", "2027-01-03")).toEqual({
    from: "2027-01-01T16:00:00.000Z",
    to: "2027-01-03T16:00:00.000Z",
  });
  expect(adminRange("", "")).toEqual({ from: undefined, to: undefined });
  expect(adminRange("2027-01-02", "")).toEqual({
    from: "2027-01-01T16:00:00.000Z",
    to: undefined,
  });
});

it("报表默认区间为最近 7 天（北京时间）", () => {
  expect(defaultReportRange(Date.parse("2027-01-02T08:00:00+08:00"))).toEqual({
    start: "2026-12-27",
    end: "2027-01-02",
  });
  // UTC 16:00 已是北京时间次日
  expect(defaultReportRange(Date.parse("2027-01-02T16:00:00Z"))).toEqual({
    start: "2026-12-28",
    end: "2027-01-03",
  });
});

it("订单与报表加载保留上次快照并只采用最新响应", async () => {
  const orders = scope.run(() => useAdminOrders())!;
  const page: Types["Page_AdminOrderDTO_"] = {
    items: [],
    page: 1,
    page_size: 20,
    total: 0,
  };
  vi.mocked(adminOrders).mockResolvedValueOnce(page);
  await orders.load({ status: "IN_TRIP", page: 1 });
  expect(adminOrders).toHaveBeenCalledWith({ status: "IN_TRIP", page: 1 });
  expect(orders.data.value).toEqual(page);
  vi.mocked(adminOrders).mockRejectedValueOnce(new Error("offline"));
  await orders.load({ page: 2 });
  expect(orders.error.value).toContain("上次");
  expect(orders.data.value).toEqual(page);
  const sample: Types["AdminReportDTO"] = {
    from_at: "2027-01-01T16:00:00Z",
    to_at: "2027-01-02T16:00:00Z",
    vehicle_type_id: null,
    timezone: "Asia/Shanghai",
    definitions: { orders: "按创建时间" },
    orders: {
      total: 1,
      immediate: 1,
      reservation: 0,
      completed: 1,
      cancelled: 0,
      abnormal_observation: 0,
      by_status: [{ status: "COMPLETED", count: 1 }],
    },
    payments: { succeeded_count: 1, succeeded_total: "8.00" },
    settlements: {
      income_total: "8.00",
      income_count: 1,
      refund_total: "0.00",
      refund_count: 0,
      net_income: "8.00",
    },
    daily: [
      {
        date: "2027-01-02",
        orders_created: 1,
        payments_succeeded: 1,
        collected_total: "8.00",
      },
    ],
  };
  const reports = scope.run(() => useAdminReport())!;
  const filters = {
    from: "2027-01-01T16:00:00.000Z",
    to: "2027-01-02T16:00:00.000Z",
  };
  vi.mocked(adminReport).mockResolvedValueOnce(sample);
  await reports.load(filters);
  expect(adminReport).toHaveBeenCalledWith(filters);
  expect(reports.data.value).toEqual(sample);
  let finish!: (value: Types["AdminReportDTO"]) => void;
  vi.mocked(adminReport).mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  const slow = reports.load(filters);
  const latest = {
    ...sample,
    payments: { succeeded_count: 0, succeeded_total: "0.00" },
  };
  vi.mocked(adminReport).mockResolvedValueOnce(latest);
  await reports.load(filters);
  finish(sample);
  await slow;
  expect(reports.data.value).toEqual(latest);
});
