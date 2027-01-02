import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, ref } from "vue";
import { getOrder } from "../../api/order";
import { quote, sampleOrder } from "./fixtures";
import { useOrderDetail } from "./useOrderDetail";
import { quoteChange } from "./useQuote";

let notice: () => void;
vi.mock("../../api/order", () => ({ getOrder: vi.fn() }));
vi.mock("../../api/http", () => ({}));
vi.mock("../../composables/orderStream", () => ({
  useOrderStream: (_: unknown, options: { onNotice: () => void }) => {
    notice = options.onNotice;
    return { connected: ref(true) };
  },
}));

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
let scope: ReturnType<typeof effectScope>;
const start = () =>
  scope.run(() =>
    useOrderDetail(
      () => waiting.id,
      () => "77",
    ),
  )!;
beforeEach(() => {
  scope = effectScope();
  vi.useFakeTimers();
  vi.stubGlobal(
    "document",
    Object.assign(new EventTarget(), { hidden: false }),
  );
  vi.stubGlobal("window", new EventTarget());
});
afterEach(() => {
  scope.stop();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

it("已连接时，旧快照在途的多条通知合并补读一次", async () => {
  vi.mocked(getOrder)
    .mockResolvedValueOnce(waiting)
    .mockResolvedValueOnce(waiting)
    .mockResolvedValueOnce(accepted);
  const detail = start();
  await vi.advanceTimersByTimeAsync(0);
  notice();
  notice();
  notice();
  expect(getOrder).toHaveBeenCalledTimes(2);
  await vi.advanceTimersByTimeAsync(4999);
  expect(getOrder).toHaveBeenCalledTimes(3);
  expect(detail.order.value).toEqual(accepted);
});

it("推送连接中快照失败三秒后重试，恢复后五秒补读遗漏的送达状态", async () => {
  vi.mocked(getOrder)
    .mockResolvedValueOnce(waiting)
    .mockRejectedValueOnce(new Error())
    .mockResolvedValueOnce(accepted)
    .mockResolvedValueOnce({ ...accepted, version: 3, status: "WAIT_PAYMENT" });
  const detail = start();
  await vi.advanceTimersByTimeAsync(0);
  notice();
  await vi.advanceTimersByTimeAsync(2999);
  expect(detail.error.value).toContain("刷新失败");
  expect(detail.order.value).toEqual(waiting);
  await vi.advanceTimersByTimeAsync(1);
  expect(detail.order.value).toEqual(accepted);
  expect(detail.error.value).toBe("");
  await vi.advanceTimersByTimeAsync(5000);
  expect(getOrder).toHaveBeenCalledTimes(4);
  expect(detail.order.value?.status).toBe("WAIT_PAYMENT");
});

it("失去权限后清除旧快照，丢弃排队通知且不再重试", async () => {
  vi.mocked(getOrder)
    .mockResolvedValueOnce(waiting)
    .mockRejectedValueOnce({
      isAxiosError: true,
      response: { status: 403, data: { error: { code: "FORBIDDEN" } } },
    });
  const detail = start();
  await vi.advanceTimersByTimeAsync(0);
  notice();
  notice();
  await vi.advanceTimersByTimeAsync(6000);
  expect(detail.denied.value).toBe(true);
  expect(detail.order.value).toBeUndefined();
  expect(getOrder).toHaveBeenCalledTimes(2);
});

it("比较最终报价，单纯换 ID 不告警，价格或条款变化提示重确认", () => {
  expect(quoteChange(quote, { ...quote, quote_id: "9876" })).toBe("");
  expect(
    quoteChange(quote, { ...quote, fare: { ...quote.fare, total: "99.00" } }),
  ).toContain("新价 ¥99.00");
  expect(quoteChange(quote, { ...quote, pricing_rule_id: "9876" })).toContain(
    "重新确认",
  );
});
