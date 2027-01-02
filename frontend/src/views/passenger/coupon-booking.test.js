import { expect, it, vi, afterEach } from "vitest";
import { effectScope, nextTick } from "vue";
import CityRide from "./CityRide.vue";
import { quote, quoteRequest } from "./fixtures";
import { cityApi } from "../../api/city";
import { createOrder, createQuote, getOrder } from "../../api/order";
import { get } from "../../api/http";
vi.mock("../../api/http", () => ({ get: vi.fn() }));
vi.mock("../../api/order", () => ({
  createOrder: vi.fn(),
  getOrder: vi.fn(),
  createQuote: vi.fn(),
}));
vi.mock("../../stores/auth", () => ({
  useAuth: () => ({ demo: true, user: { role: "PASSENGER", id: "1" } }),
}));
vi.mock("vue-router", () => ({
  useRoute: () => ({ query: {}, path: "/passenger" }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("vue", async (imp) => ({
  ...(await imp()),
  useSSRContext: () => ({ modules: new Set() }),
  onMounted: vi.fn(),
  onUnmounted: vi.fn(),
}));
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});
it("从首页展开地图再返回时保留已选行程，选点时不误触展图", async () => {
  vi.stubGlobal("sessionStorage", { length: 0, getItem: () => null });
  vi.stubGlobal("document", Object.assign(new EventTarget(), { hidden: true }));
  const scope = effectScope();
  try {
    const ride = scope.run(() =>
      CityRide.setup({ reservation: false }, { expose() {} }),
    );
    const showModal = vi.fn();
    ride.mapDialog.value = { showModal };
    ride.pick(quoteRequest.origin, "起点");
    await nextTick();
    ride.expandMap();
    ride.expandMap();
    expect(showModal).toHaveBeenCalledTimes(1);
    ride.restoreMap();
    expect(ride.mapExpanded.value).toBe(false);
    expect(ride.originText.value).toBe(quoteRequest.origin.name);
    ride.openPlaces("终点");
    ride.expandMap();
    expect(showModal).toHaveBeenCalledTimes(1);
  } finally {
    scope.stop();
  }
});
it.each([false, true])(
  "selects the highest discount, honors opt-out and books in one click, reservation=%s",
  async (reservation) => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2027-01-02T08:00:00+08:00"));
    vi.stubGlobal("sessionStorage", {
      getItem: () => null,
      setItem: () => {},
      removeItem: () => {},
    });
    vi.stubGlobal("document", {
      hidden: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    });
    get.mockImplementation(async (path) =>
      path === "/vehicle-types"
        ? [{ id: "11", name: "快车", code: "CAR", enabled: true }]
        : [
            { promotion_version_id: "2", discount_amount: "2.00" },
            { promotion_version_id: "5", discount_amount: "5.00" },
            { promotion_version_id: "4", discount_amount: "4.00" },
          ],
    );
    let calls = 0;
    createQuote.mockImplementation(async (req) => ({
      ...quote,
      route: { ...quote.route, source: "AMAP" },
      vehicle_type_id: req.vehicle_type_id,
      promotion_version_id: req.promotion_version_id,
      quote_id: String(++calls),
      fare: {
        ...quote.fare,
        total: (8 - Number(req.promotion_version_id ?? 0)).toFixed(2),
      },
    }));
    createOrder.mockImplementation(async (body) => ({
      id: "20",
      quote_id: body.quote_id,
    }));
    const scope = effectScope();
    try {
      const view = scope.run(() =>
        CityRide.setup({ reservation }, { expose() {} }),
      );
      view.pick(quoteRequest.origin, "起点");
      view.pick(quoteRequest.destination, "终点");
      if (reservation) view.departure.value = "2027-01-02T10:00";
      await nextTick();
      await view.quote();
      await nextTick();
      expect(view.offer.value.fare.total).toBe("3.00");
      expect(view.selected.value.coupon.promotion_version_id).toBe("5");
      await view.changeCoupon("2");
      expect(view.offer.value.fare.total).toBe("6.00");
      expect(createQuote.mock.lastCall[0].promotion_version_id).toBe("2");
      await view.changeCoupon("");
      await view.quote();
      await nextTick();
      expect(view.selected.value.coupon).toBeUndefined();
      expect(view.offer.value.fare.total).toBe("8.00");
      await view.changeCoupon("5");
      expect(view.offer.value.fare.total).toBe("3.00");
      expect(
        createQuote.mock.calls.every(([, provider]) => provider === "AMAP"),
      ).toBe(true);
      const quoteId = view.offer.value.quote_id;
      view.pickupNote.value = " 北门出口 ";
      await Promise.all([view.book(), view.book()]);
      expect(createOrder).toHaveBeenCalledTimes(1);
      expect(createOrder.mock.calls[0][0]).toEqual(
        reservation
          ? {
              type: "RESERVATION",
              pickup_note: "北门出口",
              appointment_at: "2027-01-02T10:00:00+08:00",
              quote_id: quoteId,
            }
          : { type: "IMMEDIATE", quote_id: quoteId, pickup_note: "北门出口" },
      );
    } finally {
      scope.stop();
    }
  },
);

it("修改预约时间后丢弃此前仍在途的报价", async () => {
  vi.stubGlobal("sessionStorage", { getItem: () => null });
  vi.stubGlobal("document", {
    hidden: true,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  });
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2027-01-02T08:00:00+08:00"));
  get.mockImplementation(async (path) =>
    path === "/vehicle-types"
      ? [{ id: "11", name: "快车", enabled: true }]
      : [],
  );
  let finish;
  createQuote.mockImplementation(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  const scope = effectScope();
  try {
    const view = scope.run(() =>
      CityRide.setup({ reservation: true }, { expose() {} }),
    );
    view.pick(quoteRequest.origin, "起点");
    view.pick(quoteRequest.destination, "终点");
    view.departure.value = "2027-01-02T11:00";
    await nextTick();
    const request = view.quote();
    await vi.waitFor(() => expect(createQuote).toHaveBeenCalled());
    view.departure.value = "2027-01-02T12:00";
    await nextTick();
    finish({ ...quote, route: { ...quote.route, source: "AMAP" } });
    await request;
    expect(view.quotes.value).toHaveLength(0);
    expect(view.offer.value).toBeUndefined();
    expect(view.stage.value).toBe("places");
  } finally {
    scope.stop();
  }
});

it("乘客自选起终点只获取常规报价，不创建或加入场景", async () => {
  vi.stubGlobal("sessionStorage", { getItem: () => null, length: 0 });
  vi.stubGlobal("document", Object.assign(new EventTarget(), { hidden: true }));
  const current = vi.spyOn(cityApi, "current");
  const createScene = vi.spyOn(cityApi, "create");
  get.mockImplementation(async (path) =>
    path === "/vehicle-types"
      ? [{ id: "11", name: "快车", enabled: true }]
      : [],
  );
  createQuote.mockResolvedValue({
    ...quote,
    route: { ...quote.route, source: "AMAP" },
  });
  const scope = effectScope();
  try {
    const ride = scope.run(() =>
      CityRide.setup({ reservation: false }, { expose() {} }),
    );
    ride.pick(quoteRequest.origin, "起点");
    ride.pick(quoteRequest.destination, "终点");
    await nextTick();
    await ride.quote();
    expect(createQuote).toHaveBeenCalledWith(
      expect.objectContaining({
        origin: expect.objectContaining({ name: quoteRequest.origin.name }),
        destination: expect.objectContaining({
          name: quoteRequest.destination.name,
        }),
      }),
      "AMAP",
    );
    expect(current).not.toHaveBeenCalled();
    expect(createScene).not.toHaveBeenCalled();
  } finally {
    scope.stop();
    current.mockRestore();
    createScene.mockRestore();
  }
});

it("刷新统一首页后，未决示例订单沿用原场景与幂等键恢复", async () => {
  const key = "city-booking:1:saved";
  const removed = vi.fn();
  vi.stubGlobal("sessionStorage", {
    length: 1,
    key: () => key,
    getItem: (k) =>
      k === key ? JSON.stringify({ key: "retry-key", quote_id: "1234" }) : null,
    setItem: vi.fn(),
    removeItem: removed,
  });
  vi.stubGlobal("document", Object.assign(new EventTarget(), { hidden: true }));
  const request = vi.spyOn(cityApi, "book").mockResolvedValue({ id: "55" });
  const scope = effectScope();
  try {
    const ride = scope.run(() =>
      CityRide.setup({ reservation: false }, { expose() {} }),
    );
    expect(ride.unresolved.value).toBe(true);
    await ride.book();
    expect(request).toHaveBeenCalledWith(
      "saved",
      { type: "IMMEDIATE", quote_id: "1234", appointment_at: null },
      "retry-key",
    );
    expect(removed).toHaveBeenCalledWith(key);
    expect(createOrder).not.toHaveBeenCalled();
  } finally {
    scope.stop();
    request.mockRestore();
  }
});

it.each([false, true])(
  "历史行程带回地点，确认前不创建订单 reverse=%s",
  async (reverse) => {
    vi.stubGlobal("sessionStorage", { length: 0, getItem: () => null });
    vi.stubGlobal(
      "document",
      Object.assign(new EventTarget(), { hidden: true }),
    );
    getOrder.mockResolvedValue({ ...quoteRequest, id: "42" });
    const scope = effectScope();
    try {
      const view = scope.run(() =>
        CityRide.setup({ reservation: false }, { expose() {} }),
      );
      await view.restoreRide("42", reverse);
      expect(view.origin.value.name).toBe(
        (reverse ? quoteRequest.destination : quoteRequest.origin).name,
      );
      expect(view.destination.value.name).toBe(
        (reverse ? quoteRequest.origin : quoteRequest.destination).name,
      );
      expect(view.stage.value).toBe("places");
      expect(createOrder).not.toHaveBeenCalled();
      expect(view.offer.value).toBeUndefined();
    } finally {
      scope.stop();
    }
  },
);
