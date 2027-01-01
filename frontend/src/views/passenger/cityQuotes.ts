import { cityApi } from "../../api/city";
import { isAxiosError } from "axios";
import { availableCoupons } from "../../api/passenger";
import type { Types } from "../../api/http";

export type VehicleQuote = {
  vehicle: Types["VehicleTypeDTO"];
  quote: Types["QuoteDTO"];
  coupon?: Types["AvailablePromotionDTO"];
};

export async function loadCityQuotes(
  scene: string,
  vehicles: Types["VehicleTypeDTO"][],
  origin: Types["PlaceDTO"],
  destination: Types["PlaceDTO"],
) {
  const items: VehicleQuote[] = [],
    failed: string[] = [];
  // Scene road insertion uses one transaction at a time, then coupon repricing
  // goes through the same trusted quote service used for the eventual order.
  const departure_at = new Date().toISOString();
  for (const vehicle of vehicles) {
    try {
      const body = {
        origin,
        destination,
        vehicle_type_id: vehicle.id,
        departure_at,
        promotion_version_id: null as string | null,
      };
      const gross = await cityApi.quote(scene, body);
      let coupons: Types["AvailablePromotionDTO"][];
      try {
        coupons = await availableCoupons({
          vehicle_type_id: vehicle.id,
          fare: gross.fare.total,
          departure_at,
        });
      } catch {
        failed.push(vehicle.name + "优惠查询失败，请重试后确认价格");
        continue;
      }
      const coupon = [...coupons].sort(
        (a, b) => Number(b.discount_amount) - Number(a.discount_amount),
      )[0];
      const quote = coupon
        ? await cityApi.quote(scene, {
            ...body,
            promotion_version_id: coupon.promotion_version_id,
          })
        : gross;
      items.push({ vehicle, quote, coupon });
    } catch (error) {
      const detail = isAxiosError(error)
        ? error.response?.data?.error?.message
        : undefined;
      failed.push(vehicle.name + "：" + (detail || "报价暂不可用，请重试"));
    }
  }
  items.sort((a, b) => Number(a.quote.fare.total) - Number(b.quote.fare.total));
  return { items, failed };
}
