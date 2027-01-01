import { beforeEach, expect, it, vi } from "vitest";
import { cityApi } from "../../api/city";
import { availableCoupons } from "../../api/passenger";
import { quote, quoteRequest } from "./fixtures";
import { loadCityQuotes } from "./cityQuotes";
vi.mock("../../api/city", () => ({ cityApi: { quote: vi.fn() } }));
vi.mock("../../api/passenger", () => ({ availableCoupons: vi.fn() }));
const vehicles = [
  { id: "11", name: "快车", code: "DEMO", enabled: true },
  { id: "12", name: "专车", code: "COMFORT", enabled: true },
];
beforeEach(() => {
  vi.resetAllMocks();
});
it("优惠价使用服务端二次报价，选择优惠金额最高的可用券", async () => {
  vi.mocked(availableCoupons).mockResolvedValue([
    { promotion_version_id: "22", discount_amount: "1.00" },
    { promotion_version_id: "23", discount_amount: "3.00" },
  ] as never);
  vi.mocked(cityApi.quote).mockImplementation(async (_id, body) => ({
    ...quote,
    vehicle_type_id: body.vehicle_type_id,
    quote_id: body.promotion_version_id ? "7002" : "7001",
    fare: {
      ...quote.fare,
      total: body.promotion_version_id ? "5.00" : "8.00",
      discount: body.promotion_version_id ? "3.00" : "0.00",
    },
  }));
  const result = await loadCityQuotes(
    "city",
    vehicles,
    quoteRequest.origin,
    quoteRequest.destination,
  );
  expect(result.items).toHaveLength(2);
  expect(result.items[0].quote.fare.total).toBe("5.00");
  expect(result.items[0].quote.quote_id).toBe("7002");
  expect(cityApi.quote).toHaveBeenNthCalledWith(
    2,
    "city",
    expect.objectContaining({
      promotion_version_id: "23",
      vehicle_type_id: "11",
    }),
    true,
  );
});
it("优惠查询失败不把原价冒充优惠后价，单车型失败仍返回其他有效车型", async () => {
  vi.mocked(cityApi.quote).mockResolvedValue(quote as never);
  vi.mocked(availableCoupons)
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce([]);
  const result = await loadCityQuotes(
    "city",
    vehicles,
    quoteRequest.origin,
    quoteRequest.destination,
  );
  expect(result.items).toHaveLength(1);
  expect(result.items[0].vehicle.id).toBe("12");
  expect(result.failed).toEqual(["快车优惠查询失败，请重试后确认价格"]);
});
