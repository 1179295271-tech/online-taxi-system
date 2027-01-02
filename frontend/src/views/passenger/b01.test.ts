import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { locate, locationError } from "../../components/location";
import { redirect } from "../../router/access";
import { passengerRoutes } from "../../router/passenger";
import {
  conflict,
  emptyHistory,
  expired,
  immediate,
  quote,
  quoteRequest,
  reservation,
  sampleOrder,
  unavailable,
  vehicles,
} from "./fixtures";
import {
  deliveryEstimate,
  etaDisplay,
  pageNumber,
  reservationMessage,
} from "./trip";
import { useQuery } from "./useQuery";

vi.mock("../../api/http", () => ({ get: vi.fn() }));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

describe("B01 乘客页面", () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: passengerRoutes,
  });
  it.each([
    "/passenger",
    "/passenger/reservation",
    "/passenger/history",
    "/passenger/orders/9007199254740993",
  ])("只允许已登录乘客访问 %s", (path) => {
    const target = router.resolve(path);
    expect(target.matched).toHaveLength(1);
    const restricted = target.meta.passengerOnly === true;
    expect(redirect("PASSENGER", path, restricted)).toBe(true);
    expect(redirect(undefined, path, restricted)).toBe("/login");
    expect(redirect("ADMIN", path, restricted)).toBe("/admin");
    expect(redirect("DRIVER", path, restricted)).toBe("/driver");
  });
  it.each([
    ["/passenger/book", "/passenger"],
    ["/passenger/simulation", "/passenger"],
    ["/passenger/simulator", "/passenger"],
    ["/passenger/book-reservation", "/passenger?trip=reservation"],
    ["/passenger/reservation", "/passenger?trip=reservation"],
  ])("旧地址 %s 保留对应叫车方式", async (from, target) => {
    await router.push(from);
    expect(router.currentRoute.value.fullPath).toBe(target);
  });
  it("定位被拒绝时提示手选，无定位能力时也能降级", async () => {
    vi.stubGlobal("navigator", {
      geolocation: {
        getCurrentPosition: (_ok: unknown, fail: (e: unknown) => void) =>
          fail({ code: 1 }),
      },
    });
    expect(await locate().catch(locationError)).toContain(
      "定位权限已拒绝，请手动选择",
    );
    vi.stubGlobal("navigator", {});
    expect(await locate().catch(locationError)).toContain("手动选择");
  });
  it("定位结果保留坐标系、精度和带时区的采集时刻", async () => {
    const timestamp = Date.parse("2027-01-02T08:00:00+08:00");
    const coords = { longitude: 117.18, latitude: 39.13, accuracy: 8 };
    const success = vi
      .fn()
      .mockImplementation((ok) => ok({ coords, timestamp }));
    vi.stubGlobal("navigator", {
      geolocation: { getCurrentPosition: success },
    });
    expect(success).not.toHaveBeenCalled();
    await expect(locate()).resolves.toEqual({
      longitude: coords.longitude,
      latitude: coords.latitude,
      accuracy_m: coords.accuracy,
      coord_system: "WGS84",
      collected_at: "2027-01-02T00:00:00.000Z",
    });
    expect(success).toHaveBeenCalledTimes(1);
  });
  it("BR-03 用北京时间检查 30 分钟和 7 天边界", () => {
    const now = Date.parse("2027-01-02T00:00:00Z");
    expect(reservationMessage("2027-01-02T08:30", now)).toBe("");
    expect(reservationMessage("2027-01-09T08:00", now)).toBe("");
    for (const value of ["", "无效", "2027-01-02T08:29", "2027-01-09T08:01"])
      expect(reservationMessage(value, now)).not.toBe("");
  });
  it("加载、失败、重试和空数据是不同状态", async () => {
    const request = vi
      .fn()
      .mockRejectedValueOnce(unavailable)
      .mockResolvedValueOnce(emptyHistory);
    const query = useQuery(request);
    const first = query.load();
    expect(query.loading.value).toBe(true);
    await first;
    expect(query.failed.value).toBe(true);
    expect(query.data.value).toBeUndefined();
    await query.load();
    expect(query.loading.value).toBe(false);
    expect(query.failed.value).toBe(false);
    expect(query.data.value).toEqual(emptyHistory);
  });
  it("更改选点后，晚到的旧请求不能覆盖新预估", async () => {
    let finish!: (s: string) => void;
    const prior = new Promise<string>((resolve) => {
      finish = resolve;
    });
    const query = useQuery(
      vi.fn().mockReturnValueOnce(prior).mockResolvedValueOnce("新预估"),
    );
    const old = query.load();
    query.reset();
    await query.load();
    finish("旧预估");
    await old;
    expect(query.data.value).toBe("新预估");
  });
  it("分页参数不合法时回到第一页", () => {
    expect(pageNumber("2")).toBe(2);
    for (const value of [
      undefined,
      "0",
      "-2",
      "1.2",
      "abc",
      ["2"],
      "999999999999999999",
    ])
      expect(pageNumber(value)).toBe(1);
  });
  it("车型、报价、建单和订单详情样例一致", () => {
    expect(quoteRequest.vehicle_type_id).toBe(vehicles[0].id);
    expect(quoteRequest.origin.coord_system).toBe(
      quoteRequest.destination.coord_system,
    );
    expect(
      Date.parse(quote.expires_at) - Date.parse(quoteRequest.departure_at),
    ).toBe(120_000);
    expect(immediate).toEqual({
      pickup_note: null,
      quote_id: quote.quote_id,
      type: "IMMEDIATE",
      appointment_at: null,
    });
    expect(reservation.appointment_at).toMatch(/\+08:00$/);
    for (const amount of Object.values(quote.fare))
      expect(amount).toMatch(/^-?\d+\.\d{2}$/);
    expect(sampleOrder.actual_fare).toBeNull();
    expect(sampleOrder.estimated_fare).toBe(quote.fare.total);
    expect(sampleOrder.quote_id).toBe(quote.quote_id);
    expect(sampleOrder.vehicle?.vehicle_type_id).toBe(
      quoteRequest.vehicle_type_id,
    );
    expect(sampleOrder.service_route.from_node_id).toBe(quote.origin.node_id);
    expect(sampleOrder.service_route.to_node_id).toBe(
      quote.destination.node_id,
    );
    expect(sampleOrder.position_updated_at).toBe(
      sampleOrder.position?.collected_at,
    );
  });
  it("D01 的冲突指向当前订单，失效报价不可继续使用", () => {
    expect(conflict.error.details).toEqual({
      order_id: sampleOrder.id,
      status: sampleOrder.status,
      version: sampleOrder.version,
    });
    expect(expired.error.details).toEqual({
      quote_id: quote.quote_id,
      reason: "EXPIRED",
      replacement_quote: null,
    });
  });
  it("送达与接驾分开，履约期间缺少实时估算时不显示下单时刻", () => {
    const booked = sampleOrder.service_eta;
    const live = { ...booked, duration_s: 120 };
    expect(deliveryEstimate("IN_TRIP", booked, live)).toMatchObject({
      minutes: 2,
      basis: "剩余行程",
    });
    expect(deliveryEstimate("ACCEPTED", booked, live)?.basis).toBe(
      "含接驾和载客时间",
    );
    expect(deliveryEstimate("ARRIVED", booked, live)?.basis).toBe(
      "按现在上车出发",
    );
    expect(
      deliveryEstimate("IN_TRIP", booked, { ...live, segment_type: "PICKUP" }),
    ).toBeNull();
    expect(
      deliveryEstimate("IN_TRIP", booked, { ...live, method: "JOURNEY_SPEED" })
        ?.source,
    ).toContain("无完整实时路况");
    expect(
      deliveryEstimate("IN_TRIP", booked, {
        ...live,
        method: "JOURNEY_TRAFFIC",
      })?.source,
    ).toContain("当前行驶速度与高德路况");
    expect(deliveryEstimate("IN_TRIP", booked, null)).toBeNull();
    expect(deliveryEstimate("DISPATCHING", booked)?.basis).toBe("下单时预计");
    expect(deliveryEstimate("CANCELLED", null, live)).toBeNull();
  });
  it("接驾与送达分别显示，缺失时间不能误报为零分钟", () => {
    expect(
      etaDisplay({
        ...sampleOrder.service_eta,
        method: "AMAP",
        model_version: null,
      }),
    ).toMatchObject({ source: "高德道路预计时长" });
    expect(etaDisplay(sampleOrder.pickup_eta)).toBeNull();
    expect(etaDisplay(sampleOrder.service_eta)).toMatchObject({
      minutes: 5,
      source: "按历史均速估算",
    });
    expect(
      etaDisplay({
        ...sampleOrder.service_eta,
        method: "UNAVAILABLE",
        duration_s: null,
        estimated_arrival_at: null,
      }),
    ).toBeNull();
    expect(
      etaDisplay({
        ...sampleOrder.service_eta,
        segment_type: "PICKUP",
        method: "RF",
        model_version: "rf-demo-v1",
        duration_s: 0,
        estimated_arrival_at: sampleOrder.service_eta.updated_at,
      }),
    ).toMatchObject({ minutes: 0, source: "随机森林预测" });
  });
});
