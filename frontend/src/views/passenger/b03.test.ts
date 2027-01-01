import { afterEach, expect, it, vi } from "vitest";
import { get, post } from "../../api/http";
import { mapPort } from "../../api/map";
import { vehicleTypes } from "../../api/passenger";
import { presets, samePoint, viewport } from "../../components/mapGeometry";
import { quote, quoteRequest } from "./fixtures";
import { useQuote, quoteBody } from "./useQuote";
import type { QuoteDTO } from "../../types/passenger";

vi.mock("../../api/http", () => ({
  get: vi.fn(),
  post: vi.fn(),
  mapImage: vi.fn(),
}));
afterEach(() => {
  vi.resetAllMocks();
  vi.useRealTimers();
});
function fresh() {
  return { ...quote, expires_at: new Date(Date.now() + 120000).toISOString() };
}
function conflict(replacement_quote: QuoteDTO | null) {
  return {
    isAxiosError: true,
    response: {
      status: 409,
      data: {
        error: {
          code: "QUOTE_CHANGED",
          details: { reason: "EXPIRED", replacement_quote },
        },
      },
    },
  };
}
it("仅调用 C02 公开车型和 D02 报价，使用业务时区，去掉高德来源字段和旧节点", async () => {
  const body = quoteBody(
    { ...presets[0], node_id: "9", address: "站点" },
    presets[1],
    "9007199254740993",
    "2027-01-02T08:00",
  );
  expect(body.origin).toEqual({
    name: "北门",
    longitude: 117.1,
    latitude: 39.1,
    coord_system: "GCJ02",
    node_id: null,
  });
  expect(body.departure_at).toBe("2027-01-02T08:00:00+08:00");
  expect(body.vehicle_type_id).toBe("9007199254740993");
  await vehicleTypes();
  expect(get).toHaveBeenCalledWith("/vehicle-types");
  const state = useQuote();
  vi.mocked(post).mockResolvedValueOnce({
    ...fresh(),
    vehicle_type_id: body.vehicle_type_id,
  });
  await state.load(body);
  expect(post).toHaveBeenCalledWith("/quotes", body);
  expect(state.confirmed.value).toBe(false);
  state.confirm();
  expect(state.confirmed.value).toBe(true);
});
it("禁止混用坐标系、转换失败或异常坐标进入请求", async () => {
  const gps = { ...presets[0], coord_system: "WGS84" as const };
  expect(() => mapPort.to_display_coordinates([gps])).toThrow(/GCJ02/);
  expect(() =>
    quoteBody({ ...presets[0], latitude: 99 }, presets[1], "1"),
  ).toThrow();
  await expect(mapPort.reference_driving(gps, presets[1])).rejects.toThrow();
  expect(get).not.toHaveBeenCalled();
  vi.mocked(get).mockResolvedValueOnce(gps);
  await expect(mapPort.reverse_geocode(gps)).rejects.toThrow();
  expect(get).toHaveBeenCalledWith("/map/reverse-geocode", {
    longitude: 117.1,
    latitude: 39.1,
    coord_system: "WGS84",
  });
});
it("常规下单调用高德道路报价并拒绝来源错误的替代报价", async () => {
  const state = useQuote("AMAP");
  vi.mocked(post).mockResolvedValueOnce({
    ...fresh(),
    route: { ...quote.route, source: "AMAP" },
    service_eta: { ...quote.service_eta, method: "AMAP", model_version: null },
  });
  await state.load(quoteRequest);
  expect(post).toHaveBeenCalledWith("/quotes/driving", quoteRequest);
  expect(state.offer.value?.route.source).toBe("AMAP");
  state.reset();
  vi.mocked(post).mockResolvedValueOnce(fresh());
  await state.load(quoteRequest);
  expect(state.offer.value).toBeUndefined();
  expect(state.error.value).toContain("不完整");
});
it("地图投影点选可还原，预设节点同坐标系", () => {
  const view = viewport(presets);
  for (const p of presets) {
    const { x, y } = view.pixel(p);
    expect(x).toBeGreaterThan(0);
    expect(x).toBeLessThan(640);
    expect(y).toBeGreaterThan(0);
    expect(y).toBeLessThan(400);
    expect(samePoint(view.point(x, y), p)).toBe(true);
  }
});
it("重复点击只请求一次，重选后迟到的报价丢弃", async () => {
  const state = useQuote();
  let finish!: (q: QuoteDTO) => void;
  vi.mocked(post).mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  const pending = state.load(quoteRequest);
  await state.load(quoteRequest);
  expect(post).toHaveBeenCalledTimes(1);
  state.reset();
  vi.mocked(post).mockResolvedValueOnce({ ...fresh(), quote_id: "99" });
  await state.load(quoteRequest);
  finish(fresh());
  await pending;
  expect(state.offer.value?.quote_id).toBe("99");
});
it("过期瞬间即使定时器未触发也不能确认，重试失败不保留可确认结果", async () => {
  vi.useFakeTimers();
  const state = useQuote();
  vi.mocked(post).mockResolvedValueOnce(fresh());
  await state.load(quoteRequest);
  vi.advanceTimersByTime(120000);
  state.confirm();
  expect(state.expired.value).toBe(true);
  expect(state.confirmed.value).toBe(false);
  vi.mocked(post).mockRejectedValueOnce(conflict(null));
  await state.load(quoteRequest);
  expect(state.offer.value).toBeUndefined();
  expect(state.error.value).toContain("过期");
});
it("金额变化进行新旧比对，替代报价与更新后的路线均需重新确认", async () => {
  const state = useQuote();
  const q = fresh();
  vi.mocked(post)
    .mockResolvedValueOnce(q)
    .mockResolvedValueOnce({
      ...q,
      quote_id: "9",
      fare: { ...q.fare, total: "9.00" },
    })
    .mockRejectedValueOnce(conflict({ ...q, quote_id: "10" }))
    .mockResolvedValueOnce({ ...q, route: { ...q.route, distance_m: 1500 } });
  await state.load(quoteRequest);
  state.confirm();
  await state.load(quoteRequest);
  expect(state.confirmed.value).toBe(false);
  expect(state.change.value).toContain("¥8.00，新价");
  expect(state.change.value).toContain("¥9.00");
  state.confirm();
  await state.load(quoteRequest);
  expect(state.confirmed.value).toBe(false);
  expect(state.offer.value?.quote_id).toBe("10");
  expect(state.change.value).toContain("重新确认");
  state.confirm();
  await state.load(quoteRequest);
  expect(state.change.value).toContain("路线");
  expect(state.confirmed.value).toBe(false);
});
it.each([
  { estimated_fare: "8.00" },
  { ...quote, route: { ...quote.route, source: "AMAP" } },
  { ...quote, vehicle_type_id: "88" },
  { ...quote, origin: { ...quote.origin, coord_system: "WGS84" } },
])("预览、参考路线或不匹配的结果不能作为报价", async (bad) => {
  const state = useQuote();
  vi.mocked(post).mockResolvedValueOnce(bad);
  await state.load(quoteRequest);
  state.confirm();
  expect(state.offer.value).toBeUndefined();
  expect(state.error.value).toBeTruthy();
  expect(state.confirmed.value).toBe(false);
});
