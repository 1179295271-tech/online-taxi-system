import {
  computed,
  onScopeDispose,
  reactive,
  ref,
  shallowRef,
  watch,
} from "vue";
import type { Types } from "../../api/http";
import { createPayment, getPayment } from "../../api/order";
import { isOrderId, orderFailure, requestKey } from "./orderCommand";

type Order = Types["OrderDTO"];
type Attempt = { key: string; id?: string };

function frozen(order: Order) {
  return (
    order.billing_status === "FROZEN" &&
    order.actual_fare !== null &&
    order.fare_detail?.total === order.actual_fare &&
    order.actual_distance_m !== null &&
    order.actual_duration_s !== null &&
    !!order.driver &&
    !!order.started_at &&
    !!order.ended_at
  );
}

// D05 的 POST 重放首次响应。拿到支付编号后，只查询 GET 的实时结果。
export function usePayment(context: {
  order: () => Order | undefined;
  passenger: () => string | undefined;
  blocked: () => boolean;
  refresh: () => Promise<void>;
  unavailable: () => void;
}) {
  const { order, passenger } = context;
  const busy = ref(false);
  const conflict = ref(false);
  const error = ref("");
  const attempt = shallowRef<Attempt>();
  const result = ref<Types["PaymentStatus"]>();
  let generation = 0;
  let storageKey = "";

  function remember(value?: Attempt) {
    attempt.value = value;
    if (value)
      sessionStorage.setItem(storageKey, value.key + ":" + (value.id ?? ""));
    else sessionStorage.removeItem(storageKey);
  }

  watch(
    [passenger, () => order()?.id, () => order()?.status],
    ([owner, id, status]) => {
      generation++;
      busy.value = conflict.value = false;
      error.value = "";
      attempt.value = result.value = undefined;
      if (!owner || !isOrderId(id)) return;
      storageKey = `tongtu.payment.${owner}.${id}`;
      if (status === "COMPLETED") remember();
      if (status !== "WAIT_PAYMENT") return;
      const [key, paymentId] = (sessionStorage.getItem(storageKey) ?? "").split(
        ":",
      );
      if (/^[0-9a-f]{32}$/.test(key)) {
        attempt.value = {
          key,
          id: isOrderId(paymentId) ? paymentId : undefined,
        };
      }
    },
    { immediate: true, flush: "sync" },
  );
  onScopeDispose(() => generation++);

  const status = computed(() => {
    const snapshot = order()?.payment_status;
    if (snapshot === "SUCCEEDED" || result.value === "SUCCEEDED")
      return "SUCCEEDED";
    if (result.value === "FAILED" && !attempt.value)
      return snapshot ?? result.value;
    return result.value ?? snapshot;
  });
  const action = computed(() => {
    const target = order();
    if (
      !target ||
      !passenger() ||
      target.status !== "WAIT_PAYMENT" ||
      !frozen(target)
    )
      return;
    if (conflict.value || status.value === "SUCCEEDED") return "refresh";
    if (attempt.value) return attempt.value.id ? "query" : "retry";
    // 其他终端发起的支付可能只有订单快照，不用新 POST 猜测支付编号。
    if (status.value && status.value !== "FAILED") return "refresh";
    return "pay";
  });
  const message = computed(() => {
    if (order()?.status !== "WAIT_PAYMENT") return "";
    if (conflict.value) return "支付记录与账单不符，请刷新订单并联系平台核实。";
    if (!action.value) return "账单尚未确认或明细不完整，请刷新订单后核对。";
    if (status.value === "SUCCEEDED")
      return "支付已确认，等待订单更新。请勿重复支付。";
    if (action.value === "retry")
      return "暂未收到支付结果，请重试原请求，不要重新支付。";
    if (action.value === "refresh")
      return "支付待核实，请刷新订单或在原支付页面查询结果。";
    if (action.value === "query")
      return status.value === "UNKNOWN"
        ? "支付结果未知，请查询支付结果，切勿重复支付。"
        : "支付处理中，请稍后查询支付结果。";
    if (status.value === "FAILED") return "上次支付已失败，可以重新发起支付。";
    return "";
  });

  async function submit() {
    const target = order();
    const operation = action.value;
    if (!target || !operation || busy.value || context.blocked()) return;
    const current = generation;
    busy.value = true;
    error.value = "";
    try {
      if (operation === "refresh") {
        await context.refresh();
        return;
      }
      const { key, id } = attempt.value ?? { key: requestKey() };
      if (!attempt.value) {
        result.value = undefined;
        remember({ key });
      }
      const payment = id
        ? await getPayment(id)
        : await createPayment(target.id, { channel: "TEST" }, key);
      if (current !== generation) return;
      if (
        !isOrderId(payment?.id) ||
        (id && payment.id !== id) ||
        payment.order_id !== target.id ||
        payment.amount !== target.actual_fare
      ) {
        conflict.value = true;
        return;
      }
      result.value = payment.status;
      if (payment.status === "FAILED") remember();
      else remember({ key, id: payment.id });
      if (payment.status === "SUCCEEDED" || payment.status === "FAILED")
        await context.refresh();
    } catch (e) {
      if (current !== generation) return;
      const failure = orderFailure(e);
      if (failure.unavailable) {
        context.unavailable();
        return;
      }
      if (
        failure.detail?.code === "PAYMENT_MISMATCH" ||
        failure.detail?.code === "PAYMENT_STATE_CONFLICT"
      ) {
        conflict.value = true;
        await context.refresh();
        return;
      }
      error.value =
        failure.detail?.message ||
        (operation === "query"
          ? "暂时无法查询，请稍后再试。"
          : "暂时无法确认支付结果。");
      // 超时或冲突都可能发生在渠道已受理之后，保留原键并核对订单。
      await context.refresh();
    } finally {
      if (current === generation) busy.value = false;
    }
  }

  return reactive({ action, busy, message, error, status, submit });
}
