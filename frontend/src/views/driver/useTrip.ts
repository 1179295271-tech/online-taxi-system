import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import type { Types } from "../../api/http";
import {
  arriveOrder,
  endOrder,
  getOrder,
  listOrders,
  startOrder,
} from "../../api/order";
import { useOrderStream } from "../../composables/orderStream";
import { orderFailure, requestKey } from "../passenger/orderCommand";

type Order = Types["OrderDTO"];
type Action = "arrive" | "start" | "end";

const ACTIVE: Order["status"][] = [
  "ACCEPTED",
  "ARRIVED",
  "IN_TRIP",
  "WAIT_PAYMENT",
];
const REQUIRED: Record<Action, Order["status"]> = {
  arrive: "ACCEPTED",
  start: "ARRIVED",
  end: "IN_TRIP",
};
// 司机履约：找出本人当前订单，按 D04 的三个行程命令推进；服务端版本与幂等键由本组合式维护。
export function useTrip(account: () => string | undefined) {
  const order = shallowRef<Order>();
  const loading = ref(false);
  const busy = ref(false);
  const error = ref("");
  const notice = ref("");
  const boardingCode = ref("");
  const denied = ref(false);
  const driver = computed(() => !!account());
  const polling = computed(
    () =>
      !!order.value &&
      order.value.status !== "COMPLETED" &&
      order.value.status !== "CANCELLED",
  );
  const can = (action: Action) =>
    computed(() => !!order.value && order.value.status === REQUIRED[action]);
  const canArrive = can("arrive");
  const canStart = can("start");
  const canEnd = can("end");
  let retry:
    | { action: Action; key: string; version: number; code?: string }
    | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let generation = 0;

  function clearTimer() {
    clearTimeout(timer);
    timer = undefined;
  }
  function unavailable() {
    clearTimer();
    order.value = retry = undefined;
    loading.value = busy.value = false;
    denied.value = true;
    error.value = "订单不存在或无权操作。";
    notice.value = "";
  }
  function show(result: Order) {
    if (order.value && order.value.id === result.id) {
      if (result.version < order.value.version) return;
      if (result.version !== order.value.version) retry = undefined;
    }
    order.value = result;
    error.value = "";
  }
  function schedule() {
    if (!polling.value || document.hidden || stream.connected.value) return;
    timer = setTimeout(() => void refresh(), 3000);
  }
  async function refresh() {
    if (!driver.value || loading.value || busy.value) return;
    clearTimer();
    const current = ++generation;
    loading.value = true;
    try {
      let result: Order | undefined;
      if (order.value) {
        result = await getOrder(order.value.id);
      } else {
        const page = await listOrders({ page: 1, page_size: 20, mode: "ALL" });
        const hit =
          page.items.find(
            (item) =>
              item.status !== "WAIT_PAYMENT" && ACTIVE.includes(item.status),
          ) ?? page.items.find((item) => item.status === "WAIT_PAYMENT");
        if (hit) result = await getOrder(hit.id);
      }
      if (current !== generation) return;
      if (result) show(result);
      else {
        order.value = undefined;
        error.value = "";
      }
    } catch (e) {
      if (current !== generation) return;
      const { detail, unavailable: lost } = orderFailure(e);
      if (lost) {
        unavailable();
        return;
      }
      error.value = order.value
        ? "刷新失败，当前为上次获取的订单。"
        : detail?.message || "订单加载失败，请重试。";
    } finally {
      if (current === generation) {
        loading.value = false;
        schedule();
      }
    }
  }
  async function command(action: Action) {
    const target = order.value;
    if (!target || busy.value || target.status !== REQUIRED[action]) return;
    if (!retry || retry.action !== action || retry.version !== target.version) {
      retry = {
        action,
        key: requestKey(),
        version: target.version,
        code: boardingCode.value,
      };
    }
    clearTimer();
    const current = ++generation;
    busy.value = true;
    notice.value = "";
    let failed = false;
    try {
      const body = { expected_version: target.version };
      const result =
        action === "start"
          ? await startOrder(
              target.id,
              { ...body, boarding_code: retry.code ?? "" },
              retry.key,
            )
          : await (action === "arrive" ? arriveOrder : endOrder)(
              target.id,
              body,
              retry.key,
            );
      if (action === "start") boardingCode.value = "";
      if (current !== generation) return;
      retry = undefined;
      show(result);
      if (action === "start" && typeof window !== "undefined")
        window.dispatchEvent(new Event("trip-started"));
      if (action === "end") {
        notice.value =
          result.billing_status === "REVIEW_REQUIRED"
            ? "结束请求已受理，但观测需核查，行程仍在进行中。"
            : result.status === "WAIT_PAYMENT"
              ? "行程已结束，账单已冻结，等待乘客支付。"
              : "";
      }
    } catch (e) {
      if (current !== generation) return;
      failed = true;
      const { detail, uncertain, unavailable: lost } = orderFailure(e);
      if (lost) {
        unavailable();
        failed = false;
        return;
      }
      if (uncertain) {
        notice.value = "结果尚未确认，请核对状态；重试将沿用原请求。";
      } else {
        retry = undefined;
        notice.value =
          detail?.code === "STATE_CONFLICT"
            ? "订单状态已变化，已为您刷新，请核对后重试。"
            : detail?.message || "操作未成功，请核对订单状态。";
      }
    } finally {
      if (current === generation) {
        busy.value = false;
        if (failed) void refresh();
        else schedule();
      }
    }
  }
  // 司机履约页复用 B09 订单订阅组件（与乘客详情同一套逻辑）：连上后停轮询，断线回退。
  const stream = useOrderStream(() => order.value?.id, {
    version: () => order.value?.version,
    onNotice: () => {
      if (document.hidden || busy.value) return;
      void refresh();
    },
  });
  watch(stream.connected, (up) => {
    if (!up && polling.value && !document.hidden) void refresh();
  });
  function resume() {
    if (!driver.value) return;
    clearTimer();
    if (!document.hidden && (polling.value || error.value)) void refresh();
  }
  watch(
    account,
    () => {
      clearTimer();
      generation++;
      loading.value = busy.value = denied.value = false;
      order.value = retry = undefined;
      error.value = notice.value = "";
      if (driver.value) void refresh();
    },
    { immediate: true, flush: "sync" },
  );
  document.addEventListener("visibilitychange", resume);
  window.addEventListener("online", resume);
  onScopeDispose(() => {
    clearTimer();
    document.removeEventListener("visibilitychange", resume);
    window.removeEventListener("online", resume);
  });
  return {
    order,
    boardingCode,
    loading,
    busy,
    error,
    notice,
    denied,
    polling,
    streamConnected: stream.connected,
    canArrive,
    canStart,
    canEnd,
    refresh,
    arrive: () => command("arrive"),
    start: () => command("start"),
    end: () => command("end"),
  };
}
