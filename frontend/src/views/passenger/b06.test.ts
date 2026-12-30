import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope } from "vue";
import {
  cancelOrder,
  createOrder,
  createQuote,
  getOrder,
} from "../../api/order";
import { quote, quoteRequest, sampleOrder } from "./fixtures";
import { useBooking } from "./useBooking";
import { useQuote } from "./useQuote";
import { useOrderDetail } from "./useOrderDetail";
import { historyFilters, historyQuery, historySearch } from "./historyFilters";

vi.mock("../../api/order", () => ({
  createQuote: vi.fn(),
  createOrder: vi.fn(),
  getOrder: vi.fn(),
  cancelOrder: vi.fn(),
}));
vi.mock("../../api/http", () => ({}));

const reservedAt = "2027-01-02T09:00:00+08:00";
const reservationRequest = { ...quoteRequest, departure_at: reservedAt };
const reservationQuote = {
  ...quote,
  quote_id: "7201",
  departure_at: reservedAt,
  expires_at: "2027-01-02T09:02:00+08:00",
};
const scheduledOrder = {
  ...sampleOrder,
  id: "9101",
  order_type: "RESERVATION" as const,
  status: "SCHEDULED" as const,
  display_status: "待预约派单",
  version: 1,
  quote_id: reservationQuote.quote_id,
  appointment_at: reservedAt,
  dispatch_at: "2027-01-02T08:45:00+08:00",
  accept_deadline: "2027-01-02T09:10:00+08:00",
  accepted_at: null,
  arrived_at: null,
  started_at: null,
  ended_at: null,
  driver: null,
  vehicle: null,
  billing_status: "NOT_READY" as const,
};
const passenger = () => "77";
let scope: ReturnType<typeof effectScope>;
const booking = (q = useQuote(), user = passenger) =>
  scope.run(() => useBooking(q, user))!;
const detail = (order = () => scheduledOrder.id) =>
  scope.run(() => useOrderDetail(order, passenger))!;
const failure = (code: string, status = 409, details = {}) => ({
  isAxiosError: true,
  response: { status, data: { error: { code, details, message: code } } },
});
let storage: Map<string, string>;

beforeEach(() => {
  scope = effectScope();
  vi.useFakeTimers();
  vi.setSystemTime(Date.parse(quoteRequest.departure_at));
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal(
    "document",
    Object.assign(new EventTarget(), { hidden: false }),
  );
  storage = new Map<string, string>();
  vi.stubGlobal("sessionStorage", {
    getItem: (key: string) => storage.get(key),
    setItem: (key: string, value: string) => storage.set(key, value),
    removeItem: (key: string) => storage.delete(key),
  });
  vi.mocked(createQuote).mockResolvedValue(quote);
  vi.mocked(createOrder).mockResolvedValue(sampleOrder);
  vi.mocked(getOrder).mockResolvedValue(sampleOrder);
});

afterEach(() => {
  scope.stop();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("预约报价确认后以预约类型与出发时刻提交，成功后清空待确认状态", async () => {
  const q = useQuote();
  const state = booking(q);
  vi.mocked(createQuote).mockResolvedValueOnce(reservationQuote);
  await q.load(reservationRequest);
  q.confirm();
  vi.mocked(createOrder).mockResolvedValueOnce(scheduledOrder);
  const id = await state.submit("RESERVATION", reservedAt);
  expect(id).toBe(scheduledOrder.id);
  expect(createOrder).toHaveBeenCalledWith(
    {
      quote_id: reservationQuote.quote_id,
      type: "RESERVATION",
      appointment_at: reservedAt,
    },
    expect.stringMatching(/^[a-f0-9]{32}$/),
  );
  expect(state.pending.value).toBeUndefined();
  expect(q.offer.value).toBeUndefined();
  expect(storage.size).toBe(0);
});

it("预约下单结果未知时保留原请求键与预约时刻，刷新后重试仍用同一请求", async () => {
  const q = useQuote();
  const state = booking(q);
  vi.mocked(createQuote).mockResolvedValueOnce(reservationQuote);
  await q.load(reservationRequest);
  q.confirm();
  vi.mocked(createOrder).mockRejectedValueOnce(new Error("timeout"));
  await state.submit("RESERVATION", reservedAt);
  expect(state.pending.value).toMatchObject({
    id: reservationQuote.quote_id,
    type: "RESERVATION",
    appointment_at: reservedAt,
  });
  const firstCall = vi.mocked(createOrder).mock.calls[0];
  // 刷新页面后只剩本地未决记录：重新创建页面状态仍用原请求重试，不生成新键。
  scope.stop();
  scope = effectScope();
  const restored = booking();
  expect(restored.pending.value).toMatchObject({
    type: "RESERVATION",
    appointment_at: reservedAt,
  });
  vi.mocked(createOrder).mockResolvedValueOnce(scheduledOrder);
  const id = await restored.submit("RESERVATION", "2030-01-01T00:00:00+08:00");
  expect(id).toBe(scheduledOrder.id);
  expect(vi.mocked(createOrder).mock.calls[1]).toEqual(firstCall);
  expect(restored.pending.value).toBeUndefined();
});

it("预约建单报价变化时按原预约时刻重询并重新确认，不自动提交", async () => {
  const q = useQuote();
  const state = booking(q);
  vi.mocked(createQuote).mockResolvedValueOnce(reservationQuote);
  await q.load(reservationRequest);
  q.confirm();
  vi.mocked(createOrder).mockRejectedValueOnce(
    failure("QUOTE_CHANGED", 409, { replacement_quote: null }),
  );
  vi.mocked(createQuote).mockResolvedValueOnce({
    ...reservationQuote,
    quote_id: "7203",
    fare: { ...reservationQuote.fare, total: "9.00" },
  });
  await state.submit("RESERVATION", reservedAt);
  expect(createQuote).toHaveBeenCalledTimes(2);
  expect(vi.mocked(createQuote).mock.calls[1][0].departure_at).toBe(reservedAt);
  expect(q.offer.value?.quote_id).toBe("7203");
  expect(q.confirmed.value).toBe(false);
  expect(createOrder).toHaveBeenCalledTimes(1);
  q.confirm();
  vi.mocked(createOrder).mockResolvedValueOnce(scheduledOrder);
  await state.submit("RESERVATION", reservedAt);
  expect(vi.mocked(createOrder).mock.calls[1][0].quote_id).toBe("7203");
});

it("预约建单被拒（预约冲突/时间非法）时清空待确认并展示服务端原因", async () => {
  const q = useQuote();
  const state = booking(q);
  vi.mocked(createQuote).mockResolvedValueOnce(reservationQuote);
  await q.load(reservationRequest);
  q.confirm();
  vi.mocked(createOrder).mockRejectedValueOnce(
    failure("RESERVATION_CONFLICT", 409),
  );
  await state.submit("RESERVATION", reservedAt);
  expect(state.pending.value).toBeUndefined();
  expect(state.message.value).toBe("RESERVATION_CONFLICT");
  expect(q.offer.value).toBeUndefined();
});

it("历史筛选支持预约类型并在查询串中保留", () => {
  const query = { type: "RESERVATION", status: "SCHEDULED", page: "2" };
  expect(historyFilters(query)).toEqual({
    page: 2,
    status: "SCHEDULED",
    order_type: "RESERVATION",
    from: undefined,
    to: undefined,
  });
  expect(historyQuery(historySearch(query), 2)).toEqual({
    page: "2",
    status: "SCHEDULED",
    start: undefined,
    end: undefined,
    type: "RESERVATION",
  });
  expect(historySearch({ type: "toString" }).type).toBe("");
  expect(historyFilters({ order_type: "toString" }).order_type).toBeUndefined();
});

it("预约单待触发时每 3 秒轮询且可取消，取消后停止轮询", async () => {
  vi.mocked(getOrder).mockResolvedValue(scheduledOrder);
  const state = detail();
  await vi.advanceTimersByTimeAsync(0);
  expect(state.order.value?.status).toBe("SCHEDULED");
  expect(state.polling.value).toBe(true);
  expect(state.canCancel.value).toBe(true);
  await vi.advanceTimersByTimeAsync(3000);
  expect(getOrder).toHaveBeenCalledTimes(2);
  state.confirming.value = true;
  state.reason.value = "计划改变";
  const cancelled = {
    ...scheduledOrder,
    status: "CANCELLED" as const,
    display_status: "已取消",
    version: 2,
    cancel_reason: "计划改变",
  };
  vi.mocked(cancelOrder).mockResolvedValueOnce(cancelled);
  vi.mocked(getOrder).mockResolvedValue(cancelled);
  await state.cancel();
  expect(cancelOrder).toHaveBeenCalledWith(
    scheduledOrder.id,
    { expected_version: 1, reason: "计划改变" },
    expect.stringMatching(/^[a-f0-9]{32}$/),
  );
  expect(state.order.value?.status).toBe("CANCELLED");
  expect(state.polling.value).toBe(false);
  const calls = vi.mocked(getOrder).mock.calls.length;
  await vi.advanceTimersByTimeAsync(9000);
  expect(getOrder).toHaveBeenCalledTimes(calls);
});
