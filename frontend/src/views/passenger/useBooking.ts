import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import { createOrder } from "../../api/order";
import type { components } from "../../types/d01";
import { isOrderId, orderFailure, requestKey } from "./orderCommand";
import type { useQuote } from "./useQuote";

type BookingType = "IMMEDIATE" | "RESERVATION";
export type PendingBooking = {
  id: string;
  key: string;
  type: BookingType;
  appointment_at?: string;
  pickup_note?: string;
};

function validPending(value: unknown): value is PendingBooking {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    typeof record.id === "string" &&
    isOrderId(record.id) &&
    typeof record.key === "string" &&
    /^[a-f0-9]{32}$/.test(record.key) &&
    (record.type === "IMMEDIATE" || record.type === "RESERVATION") &&
    (record.type !== "RESERVATION" || typeof record.appointment_at === "string")
  );
}

// 仅保留当前乘客未决的报价编号、请求键与预约时刻，刷新后由乘客主动重试。
export function readPending(raw: string | null): PendingBooking | undefined {
  if (!raw) return undefined;
  try {
    const value: unknown = JSON.parse(raw);
    if (validPending(value)) return value;
  } catch {
    /* 兼容旧格式 "quoteId:key"（即时单） */
  }
  const [id, key] = raw.split(":");
  return isOrderId(id) && /^[a-f0-9]{32}$/.test(key)
    ? { id, key, type: "IMMEDIATE" }
    : undefined;
}

export function useBooking(
  quote: ReturnType<typeof useQuote>,
  passenger: () => string | undefined,
) {
  const owner = passenger();
  const storageKey = "tongtu.booking." + owner;
  const pending = shallowRef<PendingBooking | undefined>(
    readPending(sessionStorage.getItem(storageKey)),
  );
  const busy = ref(false);
  const message = ref("");
  const locked = computed(() => busy.value || !!pending.value);
  let active = true;
  onScopeDispose(() => {
    active = false;
  });
  watch(
    quote.offer,
    () => {
      message.value = "";
    },
    { flush: "sync" },
  );

  function clear() {
    pending.value = undefined;
    sessionStorage.removeItem(storageKey);
  }

  async function submit(
    type: BookingType = "IMMEDIATE",
    appointmentAt?: string,
    pickupNote?: string,
  ) {
    if (!active || busy.value || !owner || owner !== passenger()) return;
    quote.tick();
    if (!pending.value) {
      if (!quote.confirmed.value || !quote.offer.value) return;
      if (type === "RESERVATION" && !appointmentAt) return;
      const record: PendingBooking = {
        id: quote.offer.value.quote_id,
        key: requestKey(),
        type,
        ...(pickupNote?.trim() ? { pickup_note: pickupNote.trim() } : {}),
        ...(type === "RESERVATION" ? { appointment_at: appointmentAt } : {}),
      };
      sessionStorage.setItem(storageKey, JSON.stringify(record));
      pending.value = record;
    }
    const operation = pending.value;
    busy.value = true;
    message.value = "";
    try {
      const body =
        operation.type === "RESERVATION"
          ? {
              quote_id: operation.id,
              type: "RESERVATION" as const,
              appointment_at: operation.appointment_at ?? "",
            }
          : { quote_id: operation.id, type: "IMMEDIATE" as const };
      const order = await createOrder(
        {
          ...body,
          ...(operation.pickup_note
            ? { pickup_note: operation.pickup_note }
            : {}),
        },
        operation.key,
      );
      if (!active || owner !== passenger()) return;
      if (!isOrderId(order?.id) || order.quote_id !== operation.id) return;
      clear();
      quote.reset();
      return order.id;
    } catch (error) {
      if (!active || owner !== passenger()) return;
      const { detail, uncertain } = orderFailure(error);
      if (uncertain) return;
      clear();
      if (
        detail?.code === "QUOTE_CHANGED" &&
        quote.offer.value?.quote_id === operation.id
      ) {
        const details =
          detail.details as components["schemas"]["QuoteChangedDetails"];
        await quote.renew(
          details?.replacement_quote ?? null,
          operation.type === "RESERVATION",
        );
      } else {
        quote.reset();
        message.value = detail?.message || "未能下单，请重新获取报价。";
      }
    } finally {
      busy.value = false;
    }
  }

  return { busy, locked, pending, message, submit };
}
