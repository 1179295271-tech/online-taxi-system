import { afterEach, expect, it, vi } from "vitest";
import { effectScope, ref, shallowRef } from "vue";
import { get, post, type Types } from "../../api/http";
import { driverReviews } from "../../api/driver";
import { sampleOrder } from "./fixtures";
import { useReview } from "./useReview";

vi.mock("../../api/http", () => ({ get: vi.fn(), post: vi.fn() }));

const complete: Types["OrderDTO"] = {
  ...sampleOrder,
  id: "9007199254740993",
  status: "COMPLETED",
  review_status: "AVAILABLE",
};
let scope: ReturnType<typeof effectScope>;
function form() {
  scope = effectScope();
  const order = shallowRef<Types["OrderDTO"] | undefined>(complete);
  const owner = ref<string | undefined>("2");
  const blocked = ref(false);
  const refresh = vi.fn(async () => {});
  const unavailable = vi.fn(() => {
    order.value = undefined;
  });
  const review = scope.run(() =>
    useReview({
      order: () => order.value,
      passenger: () => owner.value,
      blocked: () => blocked.value,
      refresh,
      unavailable,
    }),
  )!;
  return { order, owner, blocked, refresh, unavailable, review };
}
function failure(status: number, code: string) {
  return {
    isAxiosError: true,
    response: { status, data: { error: { code, message: "请核对" } } },
  };
}
afterEach(() => {
  scope?.stop();
  vi.resetAllMocks();
});

it("只允许已完成且可评价的本人订单提交", async () => {
  const { order, blocked, review } = form();
  for (const item of [
    { ...complete, status: "WAIT_PAYMENT" as const },
    { ...complete, review_status: "SUBMITTED" as const },
    { ...complete, review_status: "NOT_AVAILABLE" as const },
    complete,
  ]) {
    order.value = item;
    review.score = 5;
    blocked.value = item === complete;
    await review.submit();
  }
  expect(post).not.toHaveBeenCalled();
});

it("严格限制整星，按 Unicode 字符统计，双击只发一个最小请求", async () => {
  const { review, refresh } = form();
  for (const score of [0, -1, 1.5, 6]) {
    review.score = score;
    await review.submit();
  }
  review.score = 5;
  review.content = "好".repeat(1001);
  await review.submit();
  expect(post).not.toHaveBeenCalled();
  const text = "🚕".repeat(1000);
  review.content = " " + text + "  ";
  expect(review.length).toBe(1000);
  await Promise.all([review.submit(), review.submit()]);
  await review.submit();
  expect(post).toHaveBeenCalledExactlyOnceWith(
    "/orders/" + complete.id + "/reviews",
    { score: 5, content: text },
    expect.stringMatching(/^[0-9a-f]{32}$/),
  );
  expect(refresh).toHaveBeenCalledOnce();
  expect(review.confirmed).toBe(true);
  expect(review.content).toBe("");
});

it("断线后先刷新订单，仍可评价时沿用原请求键与原文", async () => {
  const { review, refresh } = form();
  review.score = 4;
  review.content = "   ";
  vi.mocked(post).mockRejectedValueOnce(new Error("offline"));
  await review.submit();
  expect(review.retry).toBe(true);
  expect(refresh).toHaveBeenCalledOnce();
  await review.submit();
  const calls = vi.mocked(post).mock.calls;
  expect(calls[0][1]).toEqual({ score: 4, content: null });
  expect(calls[1]).toEqual(calls[0]);
  expect(review.confirmed).toBe(true);
});

it("响应丢失后查到已评价，无须再次写入", async () => {
  const { review, order, refresh } = form();
  review.score = 2;
  vi.mocked(post).mockRejectedValueOnce(failure(503, "PROVIDER_UNAVAILABLE"));
  refresh.mockImplementation(async () => {
    order.value = { ...complete, review_status: "SUBMITTED" };
  });
  await review.submit();
  await review.submit();
  expect(post).toHaveBeenCalledOnce();
  expect(review.retry).toBe(false);
  expect(review.error).toBe("");
});

it("明确失败可更正，另一窗口已提交时停止重试", async () => {
  const { review } = form();
  review.score = 3;
  vi.mocked(post)
    .mockRejectedValueOnce(failure(422, "INVALID_ARGUMENT"))
    .mockRejectedValueOnce(failure(409, "REVIEW_ALREADY_EXISTS"));
  await review.submit();
  expect(review.error).toBe("请核对");
  expect(review.score).toBe(3);
  review.content = "更正";
  await review.submit();
  const calls = vi.mocked(post).mock.calls;
  expect(calls[0][2]).not.toEqual(calls[1][2]);
  expect(review.confirmed).toBe(true);
  expect(review.error).toBe("");
});

it("切换账号或订单时清空表单，丢弃旧响应，越权时关闭详情", async () => {
  const { review, owner, order, refresh, unavailable } = form();
  review.content = "上个账号的评价";
  review.score = 3;
  const old = review.submit();
  owner.value = "3";
  await old;
  expect(review.content).toBe("");
  expect(review.confirmed).toBe(false);
  expect(refresh).not.toHaveBeenCalled();
  review.score = 2;
  order.value = { ...complete, id: "12" };
  expect(review.score).toBe(0);
  review.score = 4;
  vi.mocked(post).mockRejectedValueOnce(failure(404, "RESOURCE_NOT_FOUND"));
  await review.submit();
  expect(unavailable).toHaveBeenCalledOnce();
  expect(order.value).toBeUndefined();
});
it("司机评价查询只传页码，身份取自会话", async () => {
  await driverReviews(2);
  expect(get).toHaveBeenCalledExactlyOnceWith("/drivers/me/reviews", {
    page: 2,
    mode: "REAL",
  });
});
