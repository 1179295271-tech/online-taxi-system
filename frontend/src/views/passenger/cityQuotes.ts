import { cityApi } from "../../api/city";
import { isAxiosError } from "axios";
import { availableCoupons } from "../../api/passenger";
import type { Types } from "../../api/http";

import type { QuoteRequest } from "../../types/passenger";
import { resolveQuote } from "./useQuote";

export async function rideQuote(scene: string | undefined, body: QuoteRequest) {
  if (scene) return cityApi.quote(scene, body, true);
  const { result } = await resolveQuote(body, "AMAP");
  if ((result.promotion_version_id ?? null) !== body.promotion_version_id)
    throw new Error("优惠已变化，请重新获取报价");
  return result;
}

export type VehicleQuote = {
  vehicle: Types["VehicleTypeDTO"];
  quote: Types["QuoteDTO"];
  request: QuoteRequest;
  coupons: Types["AvailablePromotionDTO"][];
  coupon?: Types["AvailablePromotionDTO"];
};

export async function loadCityQuotes(
  scene: string | undefined,
  vehicles: Types["VehicleTypeDTO"][],
  origin: Types["PlaceDTO"],
  destination: Types["PlaceDTO"],
  departure_at = new Date().toISOString(),
  preferences: ReadonlyMap<string, string> = new Map(),
) {
  const items: VehicleQuote[] = [],
    failed: string[] = [];
  // Scene road insertion uses one transaction at a time, then coupon repricing
  // goes through the same trusted quote service used for the eventual order.

  for (const vehicle of vehicles) {
    try {
      const body = {
        origin: { ...origin, node_id: origin.node_id ?? null },
        destination: { ...destination, node_id: destination.node_id ?? null },
        vehicle_type_id: vehicle.id,
        departure_at,
        promotion_version_id: null as string | null,
      };
      const gross = await rideQuote(scene, body);
      let coupons: Types["AvailablePromotionDTO"][];
      try {
        coupons = await availableCoupons({
          vehicle_type_id: vehicle.id,
          fare: gross.fare.total,
          departure_at,
        });
      } catch {
        if (scene) {
          failed.push(vehicle.name + "优惠查询失败，请重试后确认价格");
          continue;
        }
        failed.push(
          vehicle.name + "的优惠暂无法查询，当前显示未用券的正式报价",
        );
        coupons = [];
      }
      coupons.sort(
        (a, b) => Number(b.discount_amount) - Number(a.discount_amount),
      );
      const preference = preferences.get(vehicle.id);
      const coupon =
        preference === ""
          ? undefined
          : (coupons.find((c) => c.promotion_version_id === preference) ??
            coupons[0]);
      const quote = coupon
        ? await rideQuote(scene, {
            ...body,
            promotion_version_id: coupon.promotion_version_id,
          })
        : gross;
      items.push({ vehicle, quote, coupon, coupons, request: body });
    } catch (error) {
      const detail = isAxiosError(error)
        ? error.response?.data?.error?.message
        : undefined;
      failed.push(
        vehicle.name +
          "：" +
          (detail ||
            (!isAxiosError(error) && error instanceof Error
              ? error.message
              : "报价暂不可用，请重试")),
      );
    }
  }
  items.sort((a, b) => Number(a.quote.fare.total) - Number(b.quote.fare.total));
  return { items, failed };
}
