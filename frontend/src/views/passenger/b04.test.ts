import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, ref } from "vue";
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

const waiting = {
  ...sampleOrder,
  status: "DISPATCHING" as const,
  version: 1,
  started_at: null,
  arrived_at: null,
  accepted_at: null,
  driver: null,
  vehicle: null,
};
const accepted = {
  ...sampleOrder,
  status: "ACCEPTED" as const,
  version: 2,
  started_at: null,
  arrived_at: null,
};
const cancelled = {
  ...accepted,
  status: "CANCELLED" as const,
  version: 3,
  cancel_reason: "计划改变",
};
const passenger = () => "77";
const id = () => waiting.id;
let scope: ReturnType<typeof effectScope>;
const booking = (q = useQuote(), user = passenger) =>
  scope.run(() => useBooking(q, user))!;
const detail = (order = id, user: () => string | undefined = passenger) =>
  scope.run(() => useOrderDetail(order, user))!;
const failure = (code: string, status = 409, details = {}) => ({
  isAxiosError: true,
  response: { status, data: { error: { code, details, message: code } } },
});

beforeEach(() => {
  scope = effectScope();
  vi.useFakeTimers();
  vi.setSystemTime(Date.parse(quoteRequest.departure_at));
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal(
    "document",
    Object.assign(new EventTarget(), { hidden: false }),
  );
  const storage = new Map<string, string>();
  vi.stubGlobal("sessionStorage", {
    getItem: (key: string) => storage.get(key),
    setItem: (key: string, value: string) => storage.set(key, value),
    removeItem: (key: string) => storage.delete(key),
  });
  vi.mocked(createQuote).mockResolvedValue(quote);
  vi.mocked(createOrder).mockResolvedValue(waiting);
  vi.mocked(getOrder).mockResolvedValue(waiting);
});

afterEach(() => {
  scope.stop();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("仅确认后的即时单可以提交，双击只创建一次，不上传前端金额", async () => {
  const q = useQuote();
  const state = booking(q);
  await q.load(quoteRequest);
  await state.submit();
  expect(createOrder).not.toHaveBeenCalled();
  q.confirm();
  const first = state.submit();
  expect(state.locked.value).toBe(true);
  await state.submit();
  expect(await first).toBe(waiting.id);
  await state.submit();
  expect(createOrder).toHaveBeenCalledTimes(1);
  expect(createOrder).toHaveBeenCalledWith(
    { quote_id: quote.quote_id, type: "IMMEDIATE" },
    expect.stringMatching(/^[a-f0-9]{32}$/),
  );
  expect(q.confirmed.value).toBe(false);
});

it("点击时复核报价有效期，不依赖一秒定时器", async () => {
  const q = useQuote();
  const state = booking(q);
  await q.load(quoteRequest);
  q.confirm();
  vi.advanceTimersByTime(120000);
  await state.submit();
  expect(createOrder).not.toHaveBeenCalled();
  expect(q.expired.value).toBe(true);
});

it("请求结果未知时跨刷新和报价过期复用原键，不跨乘客恢复", async () => {
  const q = useQuote();
  const state = booking(q);
  await q.load(quoteRequest);
  q.confirm();
  vi.mocked(createOrder)
    .mockRejectedValueOnce(new Error("timeout"))
    .mockRejectedValueOnce(failure("REQUEST_IN_PROGRESS"));
  await state.submit();
  expect(state.pending.value).toBeTruthy();
  scope.stop();
  scope = effectScope();
  expect(booking(useQuote(), () => "78").pending.value).toBeUndefined();
  vi.advanceTimersByTime(180000);
  const restored = booking();
  await restored.submit();
  expect(await restored.submit()).toBe(waiting.id);
  const calls = vi.mocked(createOrder).mock.calls;
  expect(calls[0]).toEqual(calls[1]);
  expect(calls[0]).toEqual(calls[2]);
  expect(booking().pending.value).toBeUndefined();
});

it.each([true, false])(
  "D03 变价后仅刷新报价并要求确认（附替代报价 %s）",
  async (replacement) => {
    const q = useQuote();
    const state = booking(q);
    await q.load(quoteRequest);
    q.confirm();
    const updated = {
      ...quote,
      quote_id: "999",
      fare: { ...quote.fare, total: "9.00", distance: "1.00" },
    };
    vi.mocked(createOrder).mockRejectedValueOnce(
      failure("QUOTE_CHANGED", 409, {
        replacement_quote: replacement ? updated : null,
      }),
    );
    vi.mocked(createQuote).mockResolvedValue(updated);
    await state.submit();
    expect(createQuote).toHaveBeenCalledTimes(replacement ? 1 : 2);
    expect(q.change.value).toContain("¥9.00");
    expect(q.confirmed.value).toBe(false);
    await state.submit();
    expect(createOrder).toHaveBeenCalledTimes(1);
    q.confirm();
    vi.mocked(createOrder).mockResolvedValueOnce({
      ...waiting,
      quote_id: updated.quote_id,
    });
    await state.submit();
    const [first, second] = vi.mocked(createOrder).mock.calls;
    expect(second[0].quote_id).toBe(updated.quote_id);
    expect(second[1]).not.toBe(first[1]);
  },
);

it("已有有效订单时不重复提交，保留服务端提示", async () => {
  const q = useQuote();
  const state = booking(q);
  await q.load(quoteRequest);
  q.confirm();
  vi.mocked(createOrder).mockRejectedValueOnce(failure("ACTIVE_ORDER_EXISTS"));
  await state.submit();
  expect(state.message.value).toBe("ACTIVE_ORDER_EXISTS");
  expect(state.locked.value).toBe(false);
  expect(q.confirmed.value).toBe(false);
});

it("只按字符串 ID 读取，切换订单和退出登录立即清空并丢弃旧响应", async () => {
  const user = ref<string | undefined>("77");
  const target = ref("example");
  const state = detail(
    () => target.value,
    () => user.value,
  );
  expect(getOrder).not.toHaveBeenCalled();
  let finish!: (order: typeof waiting) => void;
  vi.mocked(getOrder).mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  target.value = waiting.id;
  expect(getOrder).toHaveBeenCalledWith("9007199254740993");
  vi.mocked(getOrder).mockResolvedValueOnce({ ...waiting, id: "8" });
  target.value = "8";
  await vi.advanceTimersByTimeAsync(0);
  finish(waiting);
  await vi.advanceTimersByTimeAsync(0);
  expect(state.order.value?.id).toBe("8");
  user.value = undefined;
  expect(state.order.value).toBeUndefined();
  await vi.advanceTimersByTimeAsync(6000);
  expect(getOrder).toHaveBeenCalledTimes(2);
});

it.each([401, 403, 404])(
  "授权查询失败 %i 立即清空旧详情并停止轮询",
  async (status) => {
    const state = detail();
    await vi.advanceTimersByTimeAsync(0);
    expect(state.order.value).toEqual(waiting);
    vi.mocked(getOrder).mockRejectedValueOnce(
      failure("RESOURCE_NOT_FOUND", status),
    );
    await vi.advanceTimersByTimeAsync(10000);
    expect(state.order.value).toBeUndefined();
    expect(state.canCancel.value).toBe(false);
    expect(state.denied.value).toBe(true);
    expect(getOrder).toHaveBeenCalledTimes(2);
  },
);

it("每三秒查询且无重叠，网络失败保留快照，恢复后更新，隐藏或销毁时停止", async () => {
  const state = detail();
  await vi.advanceTimersByTimeAsync(2999);
  expect(getOrder).toHaveBeenCalledTimes(1);
  vi.mocked(getOrder)
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValue(accepted);
  await vi.advanceTimersByTimeAsync(1);
  expect(state.error.value).toContain("刷新失败");
  expect(state.order.value).toEqual(waiting);
  window.dispatchEvent(new Event("online"));
  await state.refresh();
  expect(getOrder).toHaveBeenCalledTimes(3);
  expect(state.order.value).toEqual(accepted);
  Object.assign(document, { hidden: true });
  document.dispatchEvent(new Event("visibilitychange"));
  await vi.advanceTimersByTimeAsync(9000);
  expect(getOrder).toHaveBeenCalledTimes(3);
  Object.assign(document, { hidden: false });
  document.dispatchEvent(new Event("visibilitychange"));
  await vi.advanceTimersByTimeAsync(0);
  scope.stop();
  await vi.advanceTimersByTimeAsync(9000);
  expect(getOrder).toHaveBeenCalledTimes(4);
});

it("司机先接单时先刷新，不得自动按新版本取消；重新确认后更换请求键", async () => {
  const state = detail();
  await vi.advanceTimersByTimeAsync(0);
  state.confirming.value = true;
  for (const reason of ["  ", "甲".repeat(201)]) {
    state.reason.value = reason;
    await state.cancel();
  }
  expect(cancelOrder).not.toHaveBeenCalled();
  state.reason.value = " 计划改变 ";
  vi.mocked(cancelOrder)
    .mockRejectedValueOnce(failure("STATE_CONFLICT"))
    .mockResolvedValue(cancelled);
  vi.mocked(getOrder)
    .mockResolvedValueOnce(accepted)
    .mockResolvedValue(cancelled);
  await Promise.all([state.cancel(), state.cancel()]);
  expect(state.order.value).toEqual(accepted);
  expect(state.confirming.value).toBe(false);
  expect(state.notice.value).toContain("重新确认");
  await state.cancel();
  expect(cancelOrder).toHaveBeenCalledTimes(1);
  state.confirming.value = true;
  await state.cancel();
  const [first, second] = vi.mocked(cancelOrder).mock.calls;
  expect(first[1]).toEqual({ expected_version: 1, reason: "计划改变" });
  expect(second[1]).toEqual({ expected_version: 2, reason: "计划改变" });
  expect(first[2]).not.toBe(second[2]);
  expect(state.order.value).toEqual(cancelled);
  expect(state.canCancel.value).toBe(false);
  await vi.advanceTimersByTimeAsync(6000);
  expect(getOrder).toHaveBeenCalledTimes(3);
});

it("取消响应丢失时保留相同请求，迟到的轮询不能覆盖终态", async () => {
  const state = detail();
  await vi.advanceTimersByTimeAsync(0);
  state.confirming.value = true;
  state.reason.value = "计划改变";
  vi.mocked(cancelOrder)
    .mockRejectedValueOnce(new Error("timeout"))
    .mockResolvedValue(cancelled);
  await state.cancel();
  expect(state.notice.value).toContain("尚未确认");
  let finish!: (order: typeof waiting) => void;
  vi.mocked(getOrder)
    .mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    )
    .mockResolvedValue(cancelled);
  const old = state.refresh();
  await state.cancel();
  finish(waiting);
  await old;
  const [first, second] = vi.mocked(cancelOrder).mock.calls;
  expect(first).toEqual(second);
  expect(state.order.value).toEqual(cancelled);
});

it("轮询发现已开始，关闭取消表单且不再发送取消", async () => {
  const state = detail();
  await vi.advanceTimersByTimeAsync(0);
  state.confirming.value = true;
  state.reason.value = "计划改变";
  vi.mocked(getOrder).mockResolvedValue(sampleOrder);
  await vi.advanceTimersByTimeAsync(3000);
  await state.cancel();
  expect(cancelOrder).not.toHaveBeenCalled();
  expect(state.canCancel.value).toBe(false);
});

it("筛选按北京时间整日转为左闭右开区间，分页与返回保留条件", () => {
  const query = {
    start: "2028-02-29",
    end: "2028-02-29",
    status: "CANCELLED",
    page: "3",
  };
  expect(historyFilters(query)).toEqual({
    page: 3,
    status: "CANCELLED",
    from: "2028-02-28T16:00:00.000Z",
    to: "2028-02-29T16:00:00.000Z",
  });
  expect(historyQuery(historySearch(query), 3)).toEqual(query);
  expect(historyQuery(historySearch(query)).page).toBe("1");
  expect(
    historyFilters({
      status: "toString",
      start: "2027-02-29",
      end: ["x"],
      page: "-1",
    }),
  ).toEqual({ page: 1 });
});
