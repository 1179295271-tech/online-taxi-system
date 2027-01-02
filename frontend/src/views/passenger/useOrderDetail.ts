import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import type { Types } from "../../api/http";
import { cancelOrder, getOrder } from "../../api/order";
import { useOrderStream } from "../../composables/orderStream";
import { isOrderId, orderFailure, requestKey } from "./orderCommand";
import { useReview } from "./useReview";
import { usePayment } from "./usePayment";

type Order = Types["OrderDTO"];
const waiting = new Set<Order["status"]>([
  "SCHEDULED",
  "DISPATCHING",
  "OFFERED",
  "ACCEPTED",
  "ARRIVED",
]);

export function useOrderDetail(
  id: () => unknown,
  passenger: () => string | undefined,
) {
  const order = shallowRef<Order>();
  const loading = ref(false);
  const error = ref("");
  const notice = ref("");
  const denied = ref(false);
  const cancelling = ref(false);
  const reason = ref("");
  const confirming = ref(false);
  const polling = computed(
    () =>
      !!order.value &&
      (waiting.has(order.value.status) || order.value.status === "IN_TRIP"),
  );
  const canCancel = computed(
    () =>
      !!order.value &&
      !order.value.started_at &&
      (waiting.has(order.value.status) || order.value.status === "SCHEDULED"),
  );
  const validReason = computed(
    () =>
      !!reason.value.trim() && Array.from(reason.value.trim()).length <= 200,
  );
  let retry: { key: string; body: Types["CancelOrderRequest"] } | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let generation = 0;
  let refreshQueued = false;

  function invalidate() {
    clearTimeout(timer);
    generation++;
    refreshQueued = false;
    loading.value = false;
  }
  function unavailable() {
    order.value = retry = undefined;
    confirming.value = false;
    reason.value = notice.value = "";
    denied.value = true;
    error.value = "订单不存在或无权查看。";
  }
  function show(result: Order) {
    if (result.id !== id()) {
      unavailable();
      return;
    }
    if (order.value && result.version < order.value.version) return;
    if (order.value && result.version !== order.value.version) {
      if (confirming.value) notice.value = "订单状态已变化，请核对后重新确认。";
      confirming.value = false;
      retry = undefined;
    }
    order.value = result;
    error.value = "";
    if (!canCancel.value) reason.value = notice.value = "";
  }
  async function refresh() {
    const target = id();
    if (
      denied.value ||
      !passenger() ||
      !isOrderId(target) ||
      loading.value ||
      cancelling.value
    )
      return;
    clearTimeout(timer);
    const current = ++generation;
    loading.value = true;
    try {
      const result = await getOrder(target);
      if (current === generation) show(result);
    } catch (e) {
      if (current !== generation) return;
      if (orderFailure(e).unavailable) unavailable();
      else
        error.value = order.value
          ? "刷新失败，当前为上次获取的订单。"
          : "订单加载失败，请重试。";
    } finally {
      if (current === generation) {
        loading.value = false;
        const repeat = refreshQueued;
        refreshQueued = false;
        if (!document.hidden && !denied.value) {
          if (repeat) void refresh();
          else if (polling.value)
            timer = setTimeout(
              refresh,
              stream.connected.value && !error.value ? 5000 : 3000,
            );
        }
      }
    }
  }

  async function cancel() {
    const target = order.value;
    if (
      !target ||
      !passenger() ||
      !canCancel.value ||
      !confirming.value ||
      !validReason.value ||
      cancelling.value ||
      error.value
    )
      return;
    // 写入优先于在途轮询。只有完全相同的取消命令才能复用原键。
    invalidate();
    const current = generation;
    const text = reason.value.trim();
    if (
      !retry ||
      retry.body.reason !== text ||
      retry.body.expected_version !== target.version
    ) {
      retry = {
        key: requestKey(),
        body: { expected_version: target.version, reason: text },
      };
    }
    cancelling.value = true;
    notice.value = "";
    try {
      const result = await cancelOrder(target.id, retry.body, retry.key);
      if (current !== generation) return;
      confirming.value = false;
      retry = undefined;
      show(result);
    } catch (e) {
      if (current !== generation) return;
      const { detail, uncertain, unavailable: denied } = orderFailure(e);
      if (denied) {
        unavailable();
        return;
      }
      if (uncertain) {
        notice.value =
          "取消结果尚未确认，请核对状态。使用相同原因重试将沿用原请求。";
      } else {
        retry = undefined;
        confirming.value = false;
        notice.value =
          detail?.code === "STATE_CONFLICT"
            ? "订单状态已变化，请核对后重新确认。"
            : detail?.message || "未能取消，请核对订单状态。";
      }
    } finally {
      if (current === generation) {
        cancelling.value = false;
        if (order.value) await refresh();
      }
    }
  }

  const context = {
    order: () => order.value,
    passenger,
    blocked: () => loading.value || !!error.value,
    refresh,
    unavailable,
  };
  const payment = usePayment(context);
  const review = useReview(context);
  // 复用 B09 订单订阅组件：推送即时更新，定时补读位置与遗漏的状态变化。
  const stream = useOrderStream(
    () =>
      order.value && isOrderId(order.value.id) ? order.value.id : undefined,
    {
      version: () => order.value?.version,
      onNotice: () => {
        if (document.hidden || payment.busy || review.busy) return;
        // 读取旧快照期间到达的多条通知只补读一次，避免漏掉最后一次变化。
        if (loading.value) refreshQueued = true;
        else void refresh();
      },
    },
  );
  watch(stream.connected, (up) => {
    if (!up && polling.value && !document.hidden) void refresh();
  });
  function resume() {
    clearTimeout(timer);
    if (
      !document.hidden &&
      !payment.busy &&
      !review.busy &&
      (polling.value || error.value || order.value?.status === "WAIT_PAYMENT")
    )
      void refresh();
  }
  watch(
    [id, passenger],
    () => {
      invalidate();
      order.value = retry = undefined;
      denied.value = cancelling.value = confirming.value = false;
      error.value = notice.value = reason.value = "";
      if (isOrderId(id()) && passenger()) void refresh();
      else unavailable();
    },
    { immediate: true, flush: "sync" },
  );
  document.addEventListener("visibilitychange", resume);
  window.addEventListener("online", resume);
  onScopeDispose(() => {
    invalidate();
    document.removeEventListener("visibilitychange", resume);
    window.removeEventListener("online", resume);
  });
  return {
    order,
    payment,
    review,
    denied,
    loading,
    error,
    notice,
    refresh,
    polling,
    streamConnected: stream.connected,
    canCancel,
    cancelling,
    confirming,
    reason,
    validReason,
    cancel,
  };
}
