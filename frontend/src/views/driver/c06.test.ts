import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope } from "vue";
import type { Types } from "../../api/http";
import { driverIncome } from "../../api/driver";
import {
  arriveOrder,
  endOrder,
  getOrder,
  listOrders,
  startOrder,
} from "../../api/order";
import { sampleOrder } from "../passenger/fixtures";
import { incomeFilters, useIncome } from "./useIncome";
import { useTrip } from "./useTrip";

vi.mock("../../api/order", () => ({
  listOrders: vi.fn(),
  getOrder: vi.fn(),
  arriveOrder: vi.fn(),
  startOrder: vi.fn(),
  endOrder: vi.fn(),
}));
vi.mock("../../api/driver", () => ({ driverIncome: vi.fn() }));
vi.mock("../../api/http", () => ({}));

const summary = (status: typeof sampleOrder.status) => ({
  id: sampleOrder.id,
  order_no: sampleOrder.order_no,
  status,
  version: 2,
  is_example: false,
  actual_fare: null,
});
const page = (items: ReturnType<typeof summary>[]) => ({
  items,
  page: 1,
  page_size: 20,
  total: items.length,
});
const accepted = {
  ...sampleOrder,
  status: "ACCEPTED" as const,
  display_status: "司机已接单",
  version: 2,
  arrived_at: null,
  started_at: null,
  ended_at: null,
  billing_status: "NOT_READY" as const,
};
const arrived = {
  ...accepted,
  status: "ARRIVED" as const,
  display_status: "司机已到达",
  version: 3,
  arrived_at: "2027-01-02T08:02:00+08:00",
};
const inTrip = {
  ...arrived,
  status: "IN_TRIP" as const,
  display_status: "行程中",
  version: 4,
  started_at: "2027-01-02T08:03:00+08:00",
  billing_status: "OBSERVING" as const,
};
const reviewed = {
  ...inTrip,
  version: 5,
  billing_status: "REVIEW_REQUIRED" as const,
  billing_review_reason: "IMPLAUSIBLE_SPEED",
};
const ended = {
  ...inTrip,
  status: "WAIT_PAYMENT" as const,
  display_status: "待支付",
  version: 6,
  ended_at: "2027-01-02T08:30:00+08:00",
  billing_status: "FROZEN" as const,
  actual_fare: "27.60",
  fare_difference: "3.00",
  actual_distance_m: 13000,
  actual_duration_s: 1920,
};
const failure = (code: string, status = 409, details = {}) => ({
  isAxiosError: true,
  response: { status, data: { error: { code, details, message: code } } },
});
const driver = () => "7";
let scope: ReturnType<typeof effectScope>;
const tripOf = (account: () => string | undefined = driver) =>
  scope.run(() => useTrip(account))!;

beforeEach(() => {
  scope = effectScope();
  vi.useFakeTimers();
  vi.setSystemTime(Date.parse("2027-01-02T08:01:00+08:00"));
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal(
    "document",
    Object.assign(new EventTarget(), { hidden: false }),
  );
  vi.mocked(listOrders).mockResolvedValue(page([summary("ACCEPTED")]));
  vi.mocked(getOrder).mockResolvedValue(accepted);
});

afterEach(() => {
  scope.stop();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("未登录司机不加载订单", async () => {
  const trip = tripOf(() => undefined);
  await vi.advanceTimersByTimeAsync(0);
  expect(listOrders).not.toHaveBeenCalled();
  expect(trip.order.value).toBeUndefined();
});

it("只把进行中的本人订单作为当前行程，无进行中订单时不加载详情", async () => {
  vi.mocked(listOrders).mockResolvedValueOnce(
    page([summary("COMPLETED"), summary("CANCELLED")]),
  );
  const trip = tripOf();
  await vi.advanceTimersByTimeAsync(0);
  expect(listOrders).toHaveBeenCalledWith({
    page: 1,
    page_size: 20,
    mode: "ALL",
  });
  expect(getOrder).not.toHaveBeenCalled();
  expect(trip.order.value).toBeUndefined();
  vi.mocked(listOrders).mockResolvedValueOnce(
    page([summary("COMPLETED"), summary("ACCEPTED")]),
  );
  await trip.refresh();
  expect(getOrder).toHaveBeenCalledWith(sampleOrder.id);
  expect(trip.order.value).toEqual(accepted);
  expect(trip.canArrive.value).toBe(true);
  expect(trip.canStart.value).toBe(false);
});

it("到达、开始、结束按服务端版本推进，每个新操作使用新幂等键", async () => {
  const trip = tripOf();
  await vi.advanceTimersByTimeAsync(0);
  expect(trip.order.value).toEqual(accepted);
  vi.mocked(arriveOrder).mockResolvedValueOnce(arrived);
  await trip.arrive();
  expect(arriveOrder).toHaveBeenCalledTimes(1);
  const [arriveId, arriveBody, arriveKey] =
    vi.mocked(arriveOrder).mock.calls[0];
  expect(arriveId).toBe(sampleOrder.id);
  expect(arriveBody).toEqual({ expected_version: 2 });
  expect(arriveKey).toMatch(/^[a-f0-9]{32}$/);
  expect(trip.order.value).toEqual(arrived);
  expect(trip.canStart.value).toBe(true);
  await trip.arrive();
  expect(arriveOrder).toHaveBeenCalledTimes(1);
  vi.mocked(startOrder).mockResolvedValueOnce(inTrip);
  trip.boardingCode.value = "0234";
  await trip.start();
  expect(vi.mocked(startOrder).mock.calls[0][1]).toEqual({
    boarding_code: "0234",
    expected_version: 3,
  });
  expect(vi.mocked(startOrder).mock.calls[0][2]).not.toBe(arriveKey);
  expect(trip.order.value).toEqual(inTrip);
  expect(trip.canEnd.value).toBe(true);
  vi.mocked(endOrder).mockResolvedValueOnce(ended);
  await trip.end();
  expect(vi.mocked(endOrder).mock.calls[0][1]).toEqual({
    expected_version: 4,
  });
  expect(trip.order.value).toEqual(ended);
  expect(trip.notice.value).toContain("账单已冻结");
  expect(trip.canEnd.value).toBe(false);
});

it("结束返回待核查观测时保留行程并提示核查原因", async () => {
  vi.mocked(getOrder).mockResolvedValueOnce(inTrip);
  const trip = tripOf();
  await vi.advanceTimersByTimeAsync(0);
  expect(trip.order.value).toEqual(inTrip);
  vi.mocked(endOrder).mockResolvedValueOnce(reviewed);
  await trip.end();
  expect(endOrder).toHaveBeenCalledTimes(1);
  expect(trip.order.value?.status).toBe("IN_TRIP");
  expect(trip.order.value?.billing_status).toBe("REVIEW_REQUIRED");
  expect(trip.notice.value).toContain("核查");
  expect(trip.canEnd.value).toBe(true);
});

it("结果未知沿用原键重试，版本冲突刷新后以新键重试", async () => {
  const trip = tripOf();
  await vi.advanceTimersByTimeAsync(0);
  vi.mocked(arriveOrder)
    .mockRejectedValueOnce(new Error("timeout"))
    .mockRejectedValueOnce(failure("STATE_CONFLICT"))
    .mockResolvedValueOnce(arrived);
  await trip.arrive();
  expect(trip.notice.value).toContain("尚未确认");
  expect(trip.order.value).toEqual(accepted);
  const firstKey = vi.mocked(arriveOrder).mock.calls[0][2];
  await trip.arrive();
  expect(vi.mocked(arriveOrder).mock.calls[1][2]).toBe(firstKey);
  expect(trip.notice.value).toContain("状态已变化");
  expect(trip.order.value).toEqual(accepted);
  await trip.arrive();
  expect(vi.mocked(arriveOrder).mock.calls[2][2]).not.toBe(firstKey);
  expect(trip.order.value).toEqual(arrived);
});

it("每三秒轮询且无重叠，401/403/404 后清空订单并停止轮询", async () => {
  const trip = tripOf();
  await vi.advanceTimersByTimeAsync(0);
  expect(getOrder).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(2999);
  expect(getOrder).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1);
  expect(getOrder).toHaveBeenCalledTimes(2);
  vi.mocked(getOrder).mockRejectedValueOnce(failure("RESOURCE_NOT_FOUND", 404));
  await vi.advanceTimersByTimeAsync(3000);
  expect(trip.denied.value).toBe(true);
  expect(trip.order.value).toBeUndefined();
  await vi.advanceTimersByTimeAsync(9000);
  expect(getOrder).toHaveBeenCalledTimes(3);
});

it("页面隐藏时暂停轮询，恢复可见后继续", async () => {
  const trip = tripOf();
  await vi.advanceTimersByTimeAsync(0);
  expect(getOrder).toHaveBeenCalledTimes(1);
  Object.assign(document, { hidden: true });
  document.dispatchEvent(new Event("visibilitychange"));
  await vi.advanceTimersByTimeAsync(9000);
  expect(getOrder).toHaveBeenCalledTimes(1);
  Object.assign(document, { hidden: false });
  document.dispatchEvent(new Event("visibilitychange"));
  await vi.advanceTimersByTimeAsync(0);
  expect(getOrder).toHaveBeenCalledTimes(2);
  expect(trip.order.value).toEqual(accepted);
});

const incomePage: Types["DriverIncomeDTO"] = {
  from_at: null,
  to_at: null,
  summary: {
    total_income: "8.00",
    total_refund: "3.00",
    net_income: "5.00",
    entry_count: 2,
  },
  entries: { items: [], page: 1, page_size: 20, total: 2 },
};

it("收入日期筛选按北京时间整日转为左闭右开区间", () => {
  expect(incomeFilters("2027-01-02", "2027-01-03")).toEqual({
    from: "2027-01-01T16:00:00.000Z",
    to: "2027-01-03T16:00:00.000Z",
  });
  expect(incomeFilters("", "")).toEqual({ from: undefined, to: undefined });
  expect(incomeFilters("2027-01-02", "")).toEqual({
    from: "2027-01-01T16:00:00.000Z",
    to: undefined,
  });
});

it("收入加载只采用最新响应，失败保留上次快照", async () => {
  const income = scope.run(() => useIncome())!;
  vi.mocked(driverIncome).mockResolvedValueOnce(incomePage);
  await income.load({ page: 1 });
  expect(driverIncome).toHaveBeenCalledWith({ page: 1 });
  expect(income.data.value).toEqual(incomePage);
  vi.mocked(driverIncome).mockRejectedValueOnce(new Error("offline"));
  await income.load({ page: 2 });
  expect(income.error.value).toContain("上次");
  expect(income.data.value).toEqual(incomePage);
  let finish!: (value: Types["DriverIncomeDTO"]) => void;
  vi.mocked(driverIncome).mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  const slow = income.load({ page: 1 });
  const latest = {
    ...incomePage,
    entries: { ...incomePage.entries, page: 2 },
  };
  vi.mocked(driverIncome).mockResolvedValueOnce(latest);
  await income.load({ page: 2 });
  finish(incomePage);
  await slow;
  expect(income.data.value).toEqual(latest);
});
