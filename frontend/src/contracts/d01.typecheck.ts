/** Compile-time consumer examples. Runtime business APIs are implemented in later tasks. */
import type { components } from "../types/d01";

type Contract = components["schemas"];

export const immediateOrder: Contract["CreateOrderRequest"] = {
  quote_id: "10001",
  pickup_note: null,
  type: "IMMEDIATE",
  appointment_at: null,
};

export const acceptOrder: Contract["AcceptOrderRequest"] = {
  expected_version: 1,
  offer_id: null,
};

export function quoteForDisplay(quote: Contract["QuoteDTO"]) {
  return {
    quoteId: quote.quote_id,
    distanceKm: quote.route.distance_m / 1000,
    minutes:
      quote.service_eta.duration_s === null
        ? null
        : quote.service_eta.duration_s / 60,
    fare: quote.fare.total,
    expiresAt: quote.expires_at,
  };
}

export function conflictForRefresh(
  response: Contract["StateConflictResponse"],
) {
  return {
    orderId: response.error.details.order_id,
    status: response.error.details.status,
    version: response.error.details.version,
  };
}

// @ts-expect-error IDs are strings even when the underlying database key is numeric.
const numericId: Contract["CreateOrderRequest"]["quote_id"] = 10001;
// @ts-expect-error Money must not become a JavaScript floating-point result.
const numericFare: Contract["FareDTO"]["total"] = 24.6;
// @ts-expect-error Model versions and unknown durations do not create new ETA methods.
const inventedMethod: Contract["EtaDTO"]["method"] = "MOCK_RF";
void numericId;
void numericFare;
void inventedMethod;
