import { afterEach, expect, it, vi } from "vitest";
import { get, post, type Types } from "./http";
import {
  acceptOrder,
  arriveOrder,
  cancelOrder,
  createOrder,
  createQuote,
  createPayment,
  getOrder,
  getPayment,
  listOrders,
  startOrder,
  endOrder,
  rejectOffer,
} from "./order";

vi.mock("./http", () => ({ get: vi.fn(), post: vi.fn() }));
afterEach(() => vi.resetAllMocks());

const body: Types["QuoteRequest"] = {
  origin: {
    name: "北门",
    longitude: 117.1,
    latitude: 39.1,
    coord_system: "GCJ02",
  },
  destination: {
    name: "体育馆",
    longitude: 117.108,
    latitude: 39.1,
    coord_system: "GCJ02",
  },
  vehicle_type_id: "9007199254740993",
  departure_at: "2027-01-02T08:00:00+08:00",
};

it("D06 预约保留带时区的出发时刻，指派应答复用原键和版本", async () => {
  const reservation = {
    quote_id: "9007199254740993",
    type: "RESERVATION" as const,
    appointment_at: "2027-01-02T08:00:00+08:00",
  };
  await createOrder(reservation, "reservation-key");
  expect(post).toHaveBeenLastCalledWith(
    "/orders",
    reservation,
    "reservation-key",
  );
  await acceptOrder(
    "1",
    { expected_version: 2, offer_id: "9007199254740994" },
    "accept-key",
  );
  expect(post).toHaveBeenLastCalledWith(
    "/orders/1/accept",
    { expected_version: 2, offer_id: "9007199254740994" },
    "accept-key",
  );
  await rejectOffer("9007199254740994", { reason: "暂不便接单" }, "reject-key");
  await rejectOffer("9007199254740994", { reason: "暂不便接单" }, "reject-key");
  expect(post).toHaveBeenLastCalledWith(
    "/offers/9007199254740994/reject",
    { reason: "暂不便接单" },
    "reject-key",
  );
  const error = { error: { code: "STATE_CONFLICT" } };
  vi.mocked(post).mockRejectedValue(error);
  await expect(rejectOffer("1", { reason: "暂不便" }, "key")).rejects.toBe(
    error,
  );
});

it("D02 使用统一请求封装提交报价，ID 和时区保持原值", async () => {
  const response = { quote_id: "9007199254740994", simulated: true };
  vi.mocked(post).mockResolvedValue(response);
  expect(await createQuote(body)).toBe(response);
  expect(post).toHaveBeenCalledWith("/quotes", body);
});

it("D04 行程命令使用版本和原幂等键，结束核查结果交给页面展示", async () => {
  const body = { expected_version: 4 };
  vi.mocked(post).mockResolvedValue({
    status: "IN_TRIP",
    billing_status: "REVIEW_REQUIRED",
  });
  await arriveOrder("9007199254740993", body, "arrive-key");
  expect(post).toHaveBeenLastCalledWith(
    "/orders/9007199254740993/arrive",
    body,
    "arrive-key",
  );
  const startBody = { ...body, boarding_code: "0024" };
  await startOrder("9007199254740993", startBody, "start-key");
  expect(post).toHaveBeenLastCalledWith(
    "/orders/9007199254740993/start",
    startBody,
    "start-key",
  );
  const review = await endOrder("9007199254740993", body, "end-key");
  expect(review.billing_status).toBe("REVIEW_REQUIRED");
  expect(post).toHaveBeenLastCalledWith(
    "/orders/9007199254740993/end",
    body,
    "end-key",
  );
  const error = { error: { code: "STATE_CONFLICT", details: { version: 5 } } };
  vi.mocked(post).mockRejectedValue(error);
  await expect(endOrder("1", body, "same-key")).rejects.toBe(error);
});

it("D02 报价失败交给调用页面处理，不替换为模拟成功", async () => {
  const error = { error: { code: "ETA_UNAVAILABLE" } };
  vi.mocked(post).mockRejectedValue(error);
  await expect(createQuote(body)).rejects.toBe(error);
});

it("D03 下单、取消、接单保留同一请求键和版本，安全重试复用原内容", async () => {
  const order = { id: "9007199254740994", version: 1 };
  vi.mocked(post).mockResolvedValue(order);
  const create = { quote_id: "9007199254740993", type: "IMMEDIATE" as const };
  expect(await createOrder(create, "create-key")).toBe(order);
  expect(post).toHaveBeenLastCalledWith("/orders", create, "create-key");
  const cancel = { expected_version: 1, reason: "计划改变" };
  await cancelOrder(order.id, cancel, "cancel-key");
  expect(post).toHaveBeenLastCalledWith(
    `/orders/${order.id}/cancel`,
    cancel,
    "cancel-key",
  );
  const accept = { expected_version: 1 };
  await acceptOrder(order.id, accept, "accept-key");
  await acceptOrder(order.id, accept, "accept-key");
  expect(post).toHaveBeenLastCalledWith(
    `/orders/${order.id}/accept`,
    accept,
    "accept-key",
  );
});

it("D03 详情和列表保留 ID、时区、筛选，状态冲突原样交给页面", async () => {
  vi.mocked(get).mockResolvedValue({});
  await getOrder("9007199254740994");
  expect(get).toHaveBeenLastCalledWith("/orders/9007199254740994");
  const filters = {
    status: "ACCEPTED" as const,
    from: "2027-01-02T08:00:00+08:00",
    page: 2,
  };
  await listOrders(filters);
  expect(get).toHaveBeenLastCalledWith("/orders", filters);
  const error = { error: { code: "STATE_CONFLICT", details: { version: 2 } } };
  vi.mocked(post).mockRejectedValue(error);
  await expect(
    acceptOrder("1", { expected_version: 1 }, "same-key"),
  ).rejects.toBe(error);
});

it("D05 发起支付保留操作键与 ID，未知结果查询不重新发起扣款", async () => {
  const body = { channel: "TEST" };
  const response = { id: "9007199254740995", status: "UNKNOWN" };
  vi.mocked(post).mockResolvedValue(response);
  expect(
    await createPayment("9007199254740993", body, "payment-operation"),
  ).toBe(response);
  expect(post).toHaveBeenLastCalledWith(
    "/orders/9007199254740993/payments",
    body,
    "payment-operation",
  );
  vi.mocked(get).mockResolvedValue({ ...response, status: "SUCCEEDED" });
  const result = await getPayment(response.id);
  expect(result.status).toBe("SUCCEEDED");
  expect(get).toHaveBeenLastCalledWith("/payments/9007199254740995");
  expect(post).toHaveBeenCalledTimes(1);
});

it("D05 支付错误交给调用方保留表单与原操作键", async () => {
  const failure = { error: { code: "PAYMENT_MISMATCH" } };
  vi.mocked(post).mockRejectedValue(failure);
  await expect(
    createPayment("1", { channel: "TEST" }, "original-key"),
  ).rejects.toBe(failure);
});
