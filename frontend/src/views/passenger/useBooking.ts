import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import { createOrder } from "../../api/order";
import type { components } from "../../types/d01";
import { isOrderId, orderFailure, requestKey } from "./orderCommand";
import type { useQuote } from "./useQuote";

// 仅保留当前乘客未决的报价编号和请求键，刷新后由乘客主动重试。
export function useBooking(
  quote: ReturnType<typeof useQuote>,
  passenger: () => string | undefined,
) {
  const owner = passenger();
  const storageKey = "tongtu.booking." + owner;
  const [id, key] = (sessionStorage.getItem(storageKey) ?? "").split(":");
  const pending = shallowRef(
    isOrderId(id) && /^[a-f0-9]{32}$/.test(key) ? { id, key } : undefined,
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

  async function submit() {
    if (!active || busy.value || !owner || owner !== passenger()) return;
    quote.tick();
    if (!pending.value) {
      if (!quote.confirmed.value || !quote.offer.value) return;
      const id = quote.offer.value.quote_id;
      const key = requestKey();
      sessionStorage.setItem(storageKey, id + ":" + key);
      pending.value = { id, key };
    }
    const operation = pending.value;
    busy.value = true;
    message.value = "";
    try {
      const order = await createOrder(
        { type: "IMMEDIATE", quote_id: operation.id },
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
        await quote.renew(details?.replacement_quote ?? null);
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
