import { afterEach, expect, it, vi } from "vitest";
import { get, post, type Types } from "./http";
import {
  acceptOrder,
  cancelOrder,
  createOrder,
  createQuote,
  getOrder,
  listOrders,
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

it("D02 使用统一请求封装提交报价，ID 和时区保持原值", async () => {
  const response = { quote_id: "9007199254740994", simulated: true };
  vi.mocked(post).mockResolvedValue(response);
  expect(await createQuote(body)).toBe(response);
  expect(post).toHaveBeenCalledWith("/quotes", body);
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
