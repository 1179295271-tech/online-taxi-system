import { computed, onMounted, onUnmounted, ref } from "vue";
import { isAxiosError } from "axios";
import { cityApi, type CityState } from "../api/city";
import type { Types } from "../api/http";

export function useCity(enabled = true) {
  const scene = ref<CityState>();
  const capabilities = ref<Types["MapCapabilities"]>();
  const busy = ref(false),
    loading = ref(true),
    message = ref("");
  const active = computed(() =>
    scene.value?.orders.find(
      (o) => !["CANCELLED", "COMPLETED"].includes(o.status),
    ),
  );
  let polling = false,
    disposed = false;
  let timer: ReturnType<typeof setInterval>;
  let refreshJob: Promise<void> | undefined;
  async function run<T>(job: () => Promise<T>): Promise<T | undefined> {
    if (busy.value) return;
    busy.value = true;
    message.value = "";
    try {
      await refreshJob;
      return await job();
    } catch (error) {
      message.value = isAxiosError(error)
        ? error.response?.data?.error?.message ||
          "网络连接失败，请重试；已有订单可从历史行程恢复。"
        : error instanceof Error
          ? error.message
          : "操作失败，请重试。";
    } finally {
      busy.value = false;
    }
  }
  async function poll() {
    if (!scene.value || busy.value || polling || document.hidden) return;
    polling = true;
    const id = scene.value.id;
    try {
      const result = await cityApi.tick(id);
      if (!disposed && scene.value?.id === id) {
        scene.value = result;
        message.value = "";
      }
    } catch {
      if (!disposed && scene.value?.id === id)
        message.value = "场景连接已中断，正在自动重连；接单结果以服务端为准。";
    } finally {
      polling = false;
    }
  }
  function refresh() {
    if (polling) return refreshJob!;
    refreshJob = poll();
    return refreshJob;
  }
  onMounted(async () => {
    if (!enabled) {
      loading.value = false;
      return;
    }
    try {
      const [features, current] = await Promise.all([
        cityApi.capabilities(),
        cityApi.current(),
      ]);
      if (disposed) return;
      capabilities.value = features;
      scene.value = current ?? undefined;
    } catch {
      message.value = "城市调度服务加载失败，请刷新重试。";
    } finally {
      loading.value = false;
    }
    if (!disposed) timer = setInterval(() => void refresh(), 4000);
  });
  onUnmounted(() => {
    disposed = true;
    clearInterval(timer);
  });
  const keys = new Map<string, string>();
  async function respond(
    driver: Types["CityDriver"],
    order: Types["OrderDTO"],
    action: "ACCEPT" | "REJECT",
  ) {
    if (!scene.value) return;
    const signature = `${driver.id}:${order.id}:${order.version}:${action}`;
    const key = keys.get(signature) ?? crypto.randomUUID();
    keys.set(signature, key);
    const result = await run(() =>
      cityApi.respond(
        scene.value!.id,
        {
          driver_id: driver.id,
          order_id: order.id,
          expected_version: order.version,
          action,
        },
        key,
      ),
    );
    if (result) scene.value = result;
    else await refresh();
  }
  return {
    scene,
    capabilities,
    active,
    busy,
    loading,
    message,
    run,
    refresh,
    respond,
  };
}
