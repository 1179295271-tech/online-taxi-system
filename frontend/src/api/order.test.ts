import { afterEach, expect, it, vi } from "vitest";
import { post, type Types } from "./http";
import { createQuote } from "./order";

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
