import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, ref } from "vue";
import type { Types } from "../../api/http";
import { createPayment, getOrder, getPayment } from "../../api/order";
import { sampleOrder } from "./fixtures";
import { changedItems, differenceText, tripTime } from "./bill";
import { useOrderDetail } from "./useOrderDetail";

vi.mock("../../api/order", () => ({
  createPayment: vi.fn(),
  getPayment: vi.fn(),
  getOrder: vi.fn(),
}));

const estimate = {
  base: "8.00",
  distance: "16.20",
  duration: "5.40",
  discount: "5.00",
  rounding_adjustment: "0.00",
  total: "24.60",
};
const actual = {
  ...estimate,
  distance: "18.00",
  duration: "6.60",
  total: "27.60",
};
const bill: Types["OrderDTO"] = {
  ...sampleOrder,
  status: "WAIT_PAYMENT",
  billing_status: "FROZEN",
  ended_at: sampleOrder.estimated_end_at,
  estimated_fare_detail: estimate,
  fare_detail: actual,
  estimated_fare: estimate.total,
  actual_fare: actual.total,
  fare_difference: "3.00",
  actual_distance_m: 13000,
  actual_duration_s: 1920,
};
const completed: Types["OrderDTO"] = {
  ...bill,
  status: "COMPLETED",
  version: bill.version + 1,
  review_status: "AVAILABLE",
  payment_status: "SUCCEEDED",
  paid_at: bill.ended_at,
};
function response(status: Types["PaymentStatus"]): Types["PaymentDTO"] {
  return {
    id: "9007199254740995",
    order_id: bill.id,
    status,
    amount: "27.60",
    provider: "TEST",
    payment_parameters: null,
    provider_trade_no: null,
    updated_at: bill.created_at,
    confirmed_at: null,
  };
}
const owner = ref<string | undefined>("77");
const id = ref(bill.id);
let scope: ReturnType<typeof effectScope>;
async function open() {
  scope?.stop();
  scope = effectScope();
  const state = scope.run(() =>
    useOrderDetail(
      () => id.value,
      () => owner.value,
    ),
  )!;
  await vi.advanceTimersByTimeAsync(0);
  return state;
}
beforeEach(() => {
  id.value = bill.id;
  owner.value = "77";
  vi.useFakeTimers();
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
  vi.mocked(getOrder).mockResolvedValue(bill);
});
afterEach(() => {
  scope?.stop();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("AC-15 比较锁定的费用明细，按分显示变化，不重算总额", () => {
  expect(differenceText(bill.fare_difference)).toBe("比预估多 ¥3.00");
  expect(changedItems(estimate, actual)).toBe(
    "里程费增加 ¥1.80，时长费增加 ¥1.20",
  );
  expect(
    changedItems(estimate, {
      ...estimate,
      discount: "6.05",
      rounding_adjustment: "-0.01",
      total: "23.54",
    }),
  ).toBe("优惠抵扣增加 ¥1.05，舍入调整减少 ¥0.01");
  expect(changedItems(actual, null)).toBe("");
  expect(differenceText("-1.06")).toBe("比预估少 ¥1.06");
  expect(differenceText("0.00")).toBe("与预估相同");
  expect(differenceText(null)).not.toContain("0.00");
  expect(tripTime(null)).toBe("—");
  expect(tripTime(1920)).toBe("32 分");
  expect(tripTime(0)).toBe("0 秒");
});

it("行程中与待核查都不可支付或取消，轮询到冻结账单后停止", async () => {
  vi.mocked(getOrder)
    .mockResolvedValueOnce(sampleOrder)
    .mockResolvedValueOnce({
      ...sampleOrder,
      billing_status: "REVIEW_REQUIRED",
    });
  const state = await open();
  await state.payment.submit();
  await vi.advanceTimersByTimeAsync(3000);
  expect(state.order.value?.billing_status).toBe("REVIEW_REQUIRED");
  expect(state.canCancel.value).toBe(false);
  await state.payment.submit();
  expect(createPayment).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(9000);
  expect(getOrder).toHaveBeenCalledTimes(3);
  expect(state.payment.action).toBe("pay");
});

it.each([
  { billing_status: "NOT_READY" as const },
  { fare_detail: null },
  { actual_fare: "0.00" },
  { actual_duration_s: null },
  { ended_at: null },
  { driver: null },
  { status: "CANCELLED" as const },
  completed,
])("未满足可支付条件时不能发起支付 %#", async (fields) => {
  vi.mocked(getOrder).mockResolvedValue({ ...bill, ...fields });
  const { payment } = await open();
  expect(payment.action).toBeUndefined();
  await payment.submit();
  expect(createPayment).not.toHaveBeenCalled();
});

it("双击只提交一次。即使支付成功，也要重新读到已完成订单才给评价入口", async () => {
  const state = await open();
  vi.mocked(createPayment).mockResolvedValue(response("SUCCEEDED"));
  const first = state.payment.submit();
  expect(state.payment.busy).toBe(true);
  await state.payment.submit();
  await first;
  expect(createPayment).toHaveBeenCalledWith(
    bill.id,
    { channel: "TEST" },
    expect.stringMatching(/^[a-f0-9]{32}$/),
  );
  expect(getOrder).toHaveBeenCalledTimes(2);
  expect(state.order.value?.status).toBe("WAIT_PAYMENT");
  expect(state.order.value?.review_status).toBe("NOT_AVAILABLE");
  expect(state.payment.action).toBe("refresh");
  vi.mocked(getOrder).mockResolvedValue(completed);
  await state.payment.submit();
  expect(state.order.value).toEqual(completed);
  expect(state.payment.action).toBeUndefined();
  expect(createPayment).toHaveBeenCalledTimes(1);
});

it("零元也交给服务端确认，浏览器不传金额或内部渠道", async () => {
  const zero = {
    ...bill,
    actual_fare: "0.00",
    fare_difference: "-24.60",
    fare_detail: { ...actual, discount: "32.60", total: "0.00" },
  };
  vi.mocked(getOrder).mockResolvedValue(zero);
  vi.mocked(createPayment).mockResolvedValue({
    ...response("SUCCEEDED"),
    amount: "0.00",
    provider: "INTERNAL",
  });
  const state = await open();
  vi.mocked(getOrder).mockResolvedValue({
    ...zero,
    status: "COMPLETED",
    payment_status: "SUCCEEDED",
  });
  await state.payment.submit();
  expect(createPayment).toHaveBeenCalledWith(
    bill.id,
    { channel: "TEST" },
    expect.any(String),
  );
  expect(state.order.value?.status).toBe("COMPLETED");
});

it("丢失响应或服务端处理中，跨刷新重试仍用原键，拿到编号后只发 GET", async () => {
  vi.mocked(createPayment)
    .mockRejectedValueOnce(new Error("offline"))
    .mockRejectedValueOnce({
      isAxiosError: true,
      response: {
        status: 409,
        data: { error: { code: "REQUEST_IN_PROGRESS" } },
      },
    })
    .mockResolvedValue(response("UNKNOWN"));
  const { payment } = await open();
  await payment.submit();
  expect(payment.action).toBe("retry");
  const restored = (await open()).payment;
  await restored.submit();
  await restored.submit();
  const [first, second, third] = vi.mocked(createPayment).mock.calls;
  expect(first).toEqual(second);
  expect(first).toEqual(third);
  expect(restored.message).toContain("支付结果未知");
  vi.mocked(getPayment)
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValue(response("SUCCEEDED"));
  const state = await open();
  expect(state.payment.action).toBe("query");
  await state.payment.submit();
  expect(state.payment.error).toContain("无法查询");
  vi.mocked(getOrder).mockResolvedValue(completed);
  await state.payment.submit();
  expect(getPayment).toHaveBeenCalledWith(response("UNKNOWN").id);
  expect(state.order.value).toEqual(completed);
  expect(createPayment).toHaveBeenCalledTimes(3);
});

it.each(["UNKNOWN", "PROCESSING", "CREATED"] as const)(
  "在途 %s 不自动扣款，渠道明确失败后才允许手动换键",
  async (status) => {
    const state = await open();
    vi.mocked(createPayment).mockResolvedValue(response(status));
    await state.payment.submit();
    expect(state.payment.message).toContain("查询支付结果");
    vi.mocked(getPayment)
      .mockResolvedValueOnce(response(status))
      .mockResolvedValue(response("FAILED"));
    await state.payment.submit();
    expect(state.payment.action).toBe("query");
    vi.mocked(getOrder).mockResolvedValue({
      ...bill,
      payment_status: "FAILED",
    });
    await state.payment.submit();
    expect(state.payment.message).toContain("失败");
    expect(state.payment.action).toBe("pay");
    expect(createPayment).toHaveBeenCalledTimes(1);
    await state.payment.submit();
    const [first, second] = vi.mocked(createPayment).mock.calls;
    expect(first[2]).not.toBe(second[2]);
  },
);

it("从其他设备打开在途单可以刷新，不能新发起支付", async () => {
  vi.mocked(getOrder).mockResolvedValue({ ...bill, payment_status: "UNKNOWN" });
  const state = await open();
  expect(state.payment.action).toBe("refresh");
  vi.mocked(getOrder).mockResolvedValue(completed);
  await state.payment.submit();
  expect(createPayment).not.toHaveBeenCalled();
  expect(state.order.value).toEqual(completed);
});

it("切换乘客或订单丢弃迟到响应，原键只为该乘客该订单保留", async () => {
  let finish!: (value: Types["PaymentDTO"]) => void;
  vi.mocked(createPayment).mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  const state = await open();
  const old = state.payment.submit();
  owner.value = "78";
  await vi.advanceTimersByTimeAsync(0);
  finish(response("SUCCEEDED"));
  await old;
  expect(state.payment.action).toBe("pay");
  owner.value = "77";
  await vi.advanceTimersByTimeAsync(0);
  expect(state.payment.action).toBe("retry");
  vi.mocked(getOrder).mockResolvedValue({ ...bill, id: "123" });
  id.value = "123";
  await vi.advanceTimersByTimeAsync(0);
  expect(state.payment.action).toBe("pay");
});

it.each([{ amount: "27.61" }, { order_id: "8" }])(
  "支付结果与账单不符时只允许刷新，禁止重付 %#",
  async (fields) => {
    const state = await open();
    vi.mocked(createPayment).mockResolvedValue({
      ...response("SUCCEEDED"),
      ...fields,
    });
    await state.payment.submit();
    expect(state.payment.message).toContain("不符");
    expect(state.order.value).toEqual(bill);
    expect(state.payment.action).toBe("refresh");
    await state.payment.submit();
    expect(createPayment).toHaveBeenCalledTimes(1);
  },
);

it("查询支付编号与原记录不一致时提示核查", async () => {
  const state = await open();
  vi.mocked(createPayment).mockResolvedValue(response("PROCESSING"));
  await state.payment.submit();
  vi.mocked(getPayment).mockResolvedValue({
    ...response("SUCCEEDED"),
    id: "8888",
  });
  await state.payment.submit();
  expect(state.payment.action).toBe("refresh");
  expect(state.payment.message).toContain("核实");
  expect(state.order.value).toEqual(bill);
});

it("支付查询授权失效后清空详情", async () => {
  const state = await open();
  vi.mocked(createPayment).mockResolvedValue(response("UNKNOWN"));
  await state.payment.submit();
  vi.mocked(getPayment).mockRejectedValueOnce({
    isAxiosError: true,
    response: { status: 404 },
  });
  await state.payment.submit();
  expect(state.order.value).toBeUndefined();
  expect(state.payment.action).toBeUndefined();
});

it("订单刷新失败时，过期快照禁止支付", async () => {
  const state = await open();
  vi.mocked(getOrder).mockRejectedValueOnce(new Error("offline"));
  await state.refresh();
  await state.payment.submit();
  expect(createPayment).not.toHaveBeenCalled();
});
