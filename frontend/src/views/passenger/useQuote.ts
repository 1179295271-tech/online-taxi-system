import { computed, ref, shallowRef } from "vue";
import { isAxiosError } from "axios";
import { coords, displayPoints } from "../../api/map";
import { createQuote } from "../../api/order";
import type { Types } from "../../api/http";
import type { MapStop, QuoteRequest } from "../../types/passenger";
import type { components } from "../../types/d01";

export type Offer = Types["QuoteDTO"];

export function quoteBody(
  start: MapStop,
  end: MapStop,
  vehicle: string,
  reservedTime?: string,
): QuoteRequest {
  displayPoints([start, end]);
  const place = (p: MapStop) => ({ ...coords(p), name: p.name, node_id: null });
  return {
    origin: place(start),
    destination: place(end),
    vehicle_type_id: vehicle,
    departure_at: reservedTime
      ? reservedTime + ":00+08:00"
      : new Date().toISOString(),
    promotion_version_id: null,
  };
}

function validateQuote(
  offer: Offer,
  request: QuoteRequest,
  provider: "SELF_DIJKSTRA" | "AMAP",
) {
  if (
    !/^[1-9]\d*$/.test(offer?.quote_id ?? "") ||
    offer.vehicle_type_id !== request.vehicle_type_id ||
    offer.route?.source !== provider ||
    !offer.origin?.node_id ||
    !offer.destination?.node_id ||
    offer.service_eta?.segment_type !== "SERVICE" ||
    offer.service_eta.duration_s == null ||
    offer.service_eta.method === "UNAVAILABLE" ||
    !offer.service_eta.estimated_arrival_at ||
    !Number.isFinite(Date.parse(offer.service_eta.estimated_arrival_at)) ||
    !Number.isFinite(Date.parse(offer.service_eta.updated_at)) ||
    !offer.route.polyline?.length ||
    !/^\d+\.\d{2}$/.test(offer.fare?.total ?? "") ||
    !Number.isFinite(Date.parse(offer.expires_at))
  )
    throw new Error("正式报价数据不完整，请重新获取。");
  displayPoints([offer.origin, offer.destination, ...offer.route.polyline]);
}

// 不比较每次请求都会改变的 ID 和生成时间。即使内容相同也不能沿用旧 ID 的确认。
function terms(q: Offer) {
  return JSON.stringify([
    q.fare,
    q.pricing_rule_id,
    q.promotion_version_id,
    q.origin,
    q.destination,
    q.vehicle_type_id,
    q.route,
    q.service_eta.duration_s,
    q.service_eta.method,
    q.service_eta.model_version,
    q.simulated,
    q.historical_basis_version,
  ]);
}

// 比较两次展示给乘客的最终报价，不把选券前的试算当成已展示的价格。
export function quoteChange(
  previous: Offer | undefined,
  result: Offer,
  replaced = false,
) {
  if (!replaced && (!previous || terms(result) === terms(previous))) return "";
  return previous && previous.fare.total !== result.fare.total
    ? "报价已变化，原价 ¥" +
        previous.fare.total +
        "，新价 ¥" +
        result.fare.total +
        "，请重新确认。"
    : "报价已变化，请核对匹配地点、路线、时长与费用后重新确认。";
}

function failure(error: unknown) {
  if (!isAxiosError(error))
    return error instanceof Error ? error.message : "报价暂不可用，请重试。";
  if (error.response?.status === 404)
    return "当前后端尚未提供 D02 正式报价，请同步服务后重试。";
  const detail = error.response?.data?.error;
  if (detail?.code === "QUOTE_CHANGED")
    return "原报价已变化或过期，请重新获取并确认。";
  return detail?.message || "暂时无法获取正式报价，请稍后重试。";
}

export async function resolveQuote(
  body: QuoteRequest,
  provider: "SELF_DIJKSTRA" | "AMAP",
  replacement?: Offer | null,
) {
  let result: Offer;
  let replaced = replacement !== undefined;
  try {
    result = replacement ?? (await createQuote(body, provider));
  } catch (e) {
    const detail: components["schemas"]["QuoteChangedError"] | undefined =
      isAxiosError(e) ? e.response?.data?.error : undefined;
    if (detail?.code !== "QUOTE_CHANGED" || !detail.details?.replacement_quote)
      throw e;
    result = detail.details.replacement_quote;
    replaced = true;
  }
  validateQuote(result, body, provider);
  return { result, replaced };
}

export function useQuote(provider: "SELF_DIJKSTRA" | "AMAP" = "SELF_DIJKSTRA") {
  const offer = shallowRef<Offer>(),
    loading = ref(false),
    error = ref(""),
    change = ref(""),
    confirmedId = ref("");
  let previous: Offer | undefined;
  let lastRequest: QuoteRequest | undefined;
  let version = 0;
  const now = ref(Date.now());
  const expired = computed(
    () => !!offer.value && Date.parse(offer.value.expires_at) <= now.value,
  );
  const confirmed = computed(
    () =>
      !expired.value &&
      !!offer.value &&
      confirmedId.value === offer.value.quote_id,
  );
  function tick() {
    now.value = Date.now();
    if (expired.value) confirmedId.value = "";
  }
  function reset() {
    version++;
    previous = undefined;
    lastRequest = undefined;
    offer.value = undefined;
    confirmedId.value = error.value = change.value = "";
    loading.value = false;
  }
  async function load(body: QuoteRequest, replacement?: Offer | null) {
    if (loading.value) return;
    const current = ++version;
    lastRequest = body;
    loading.value = true;
    error.value = change.value = confirmedId.value = "";
    offer.value = undefined;
    try {
      const { result, replaced } = await resolveQuote(
        body,
        provider,
        replacement,
      );
      if (current !== version) return;
      change.value = quoteChange(previous, result, replaced);
      offer.value = previous = result;
      tick();
    } catch (e) {
      if (current === version) error.value = failure(e);
    } finally {
      if (current === version) loading.value = false;
    }
  }
  // D03 拒绝旧报价后，只更新报价，不自动确认或再次提交订单。
  // 预约报价保留原预约出发时刻；即时报价按当前时刻重新询价。
  function renew(replacement: Offer | null, keepDeparture = false) {
    if (lastRequest)
      return load(
        keepDeparture
          ? lastRequest
          : { ...lastRequest, departure_at: new Date().toISOString() },
        replacement,
      );
  }
  function confirm() {
    tick();
    if (offer.value && !expired.value && !loading.value)
      confirmedId.value = offer.value.quote_id;
  }
  return {
    offer,
    loading,
    error,
    change,
    expired,
    confirmed,
    tick,
    reset,
    load,
    confirm,
    renew,
  };
}
