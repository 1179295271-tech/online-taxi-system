import { expect, it, vi, afterEach } from "vitest";
import { effectScope } from "vue";
import Home from "./Home.vue";
import { quote } from "./fixtures";
import { createOrder, createQuote } from "../../api/order";
import { get } from "../../api/http";
vi.mock("../../api/http", () => ({ get: vi.fn() }));
vi.mock("../../api/order", () => ({
  createOrder: vi.fn(),
  createQuote: vi.fn(),
}));
vi.mock("../../stores/auth", () => ({
  useAuth: () => ({ demo: true, user: { role: "PASSENGER", id: "1" } }),
}));
vi.mock("vue-router", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("./MapPicker.vue", () => ({ default: {} }));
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
    get.mockResolvedValue([
      { promotion_version_id: "2", discount_amount: "2.00" },
      { promotion_version_id: "5", discount_amount: "5.00" },
      { promotion_version_id: "4", discount_amount: "4.00" },
    ]);
    let calls = 0;
    createQuote.mockImplementation(async (req) => ({
      ...quote,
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
        Home.setup({ reservation }, { expose() {} }),
      );
      view.vehicle.value = "11";
      if (reservation) view.departure.value = "2027-01-02T10:00";
      await view.query();
      expect(view.offer.value.fare.total).toBe("3.00");
      expect(view.selectedCoupon.value).toBe("5");
      await view.selectCoupon("2");
      expect(view.offer.value.fare.total).toBe("6.00");
      expect(createQuote.mock.lastCall[0].promotion_version_id).toBe("2");
      await view.selectCoupon("5");
      view.toggleCoupon({ target: { checked: false } });
      await Promise.resolve();
      await Promise.resolve();
      await view.query();
      expect(view.selectedCoupon.value).toBe("");
      expect(view.offer.value.fare.total).toBe("8.00");
      view.toggleCoupon({ target: { checked: true } });
      await Promise.resolve();
      await Promise.resolve();
      expect(view.offer.value.fare.total).toBe("3.00");
      const quoteId = view.offer.value.quote_id;
      await Promise.all([view.book(), view.book()]);
      expect(createOrder).toHaveBeenCalledTimes(1);
      expect(createOrder.mock.calls[0][0]).toEqual(
        reservation
          ? {
              type: "RESERVATION",
              appointment_at: "2027-01-02T10:00:00+08:00",
              quote_id: quoteId,
            }
          : { type: "IMMEDIATE", quote_id: quoteId },
      );
    } finally {
      scope.stop();
    }
  },
);
