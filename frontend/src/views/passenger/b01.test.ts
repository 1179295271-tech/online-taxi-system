import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { orders } from "../../api/order";
import { passengerSummary } from "../../api/passenger";
import { locate, locationError } from "../../components/location";
import { redirect } from "../../router/access";
import { passengerRoutes } from "../../router/passenger";
import {
  conflict,
  emptyHistory,
  immediate,
  quote,
  quoteRequest,
  reservation,
  sampleOrder,
  unavailable,
  vehicles,
} from "./fixtures";
import { pageNumber, reservationMessage } from "./trip";
import { useQuery } from "./useQuery";

vi.mock("../../api/http", () => ({ get: vi.fn() }));
vi.mock("../../api/order", () => ({ orders: vi.fn() }));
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
  it("订单 ID 保持为字符串，不给未命中的订单填充样例", async () => {
    vi.mocked(orders).mockResolvedValue({
      ...emptyHistory,
      total: 1,
      items: [sampleOrder],
    });
    expect(await passengerSummary("9007199254740993", 1)).toBe(sampleOrder);
    expect(await passengerSummary("9007199254740992", 1)).toBeUndefined();
    expect(await passengerSummary("example", 1)).toBeUndefined();
    expect(orders).toHaveBeenCalledTimes(2);
    expect(orders).toHaveBeenCalledWith(1);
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
  it("C01 目录与 D01 报价、订单和冲突样例对应", () => {
    expect(quoteRequest.vehicle_type_id).toBe(vehicles[0].id);
    expect(quoteRequest.origin.coord_system).toBe(
      quoteRequest.destination.coord_system,
    );
    expect(
      Date.parse(quote.expires_at) - Date.parse(quoteRequest.departure_at),
    ).toBe(120_000);
    expect(immediate).toEqual({
      quote_id: quote.quote_id,
      type: "IMMEDIATE",
      appointment_at: null,
    });
    expect(reservation.appointment_at).toMatch(/\+08:00$/);
    for (const amount of Object.values(quote.fare))
      expect(amount).toMatch(/^-?\d+\.\d{2}$/);
    expect(sampleOrder.actual_fare).toBeNull();
    expect(sampleOrder.estimated_fare).toBe(quote.fare.total);
    expect(conflict.error.details).toEqual({
      status: sampleOrder.status,
      version: sampleOrder.version,
    });
  });
});
