import { computed, onScopeDispose, ref, watch } from "vue";
import { cityApi } from "../api/city";
import type { Types } from "../api/http";

export type JourneyAction = Types["JourneyStep"]["action"];
type Pending = { body: Types["JourneyStep"]; key: string };
export function useJourney(
  scene: () => string | undefined,
  order: () => string,
) {
  const data = ref<Types["JourneyDTO"]>(),
    busy = ref(false),
    error = ref(""),
    pending = ref<Pending>();
  let generation = 0,
    syncError = false,
    alive = true,
    loading = false,
    timer: ReturnType<typeof setTimeout>;
  const storageKey = () => `demo-step:${scene()}:${order()}`;
  function restore() {
    try {
      const value = JSON.parse(sessionStorage.getItem(storageKey()) || "null");
      if (
        typeof value?.key === "string" &&
        value?.body?.order_id === order() &&
        ["PREPARE", "MOVE", "PAUSE", "ARRIVE", "START", "END"].includes(
          value.body.action,
        )
      )
        pending.value = value;
    } catch {
      /* Retry in memory when browser storage is unavailable. */
    }
  }
  function persist(key: string, value?: Pending) {
    try {
      if (value) sessionStorage.setItem(key, JSON.stringify(value));
      else sessionStorage.removeItem(key);
    } catch {
      /* Server idempotency still protects retries in the open page. */
    }
  }
  async function load() {
    clearTimeout(timer);
    if (!alive || loading || busy.value || !order() || document.hidden) return;
    loading = true;
    const current = generation,
      id = scene(),
      oid = order();
    try {
      const result = await cityApi.journey(id, oid);
      if (alive && current === generation) {
        data.value = result;
        if (!pending.value && syncError) error.value = "";
        syncError = false;
      }
    } catch {
      if (alive && current === generation) {
        syncError = true;
        error.value = "分步进度暂未同步，请刷新；不要重复创建行程。";
      }
    } finally {
      loading = false;
      if (alive && !document.hidden)
        timer = setTimeout(
          () => void load(),
          current === generation ? 2500 : 0,
        );
    }
  }
  async function send(action: JourneyAction, boardingCode?: string) {
    if (busy.value || !data.value) return;
    const current = ++generation,
      id = scene(),
      storage = storageKey();
    pending.value ??= {
      body: {
        action,
        ...(action === "START" ? { boarding_code: boardingCode } : {}),
        order_id: order(),
        expected_version: data.value.order.version,
        expected_revision: data.value.revision,
      },
      key: crypto.randomUUID(),
    };
    const attempt = pending.value;
    persist(storage, attempt);
    busy.value = true;
    error.value = "";
    try {
      const result = await cityApi.journeyStep(id, attempt.body, attempt.key);
      persist(storage);
      if (!alive || current !== generation) return;
      data.value = result;
      pending.value = undefined;
    } catch (failure) {
      if (!alive || current !== generation) return;
      const response = (
        failure as {
          response?: {
            status?: number;
            data?: { error?: { code?: string; message?: string } };
          };
        }
      ).response;
      if (
        response &&
        [403, 404, 409, 422, 503].includes(response.status ?? 0) &&
        response.data?.error?.code !== "REQUEST_IN_PROGRESS"
      ) {
        pending.value = undefined;
        persist(storage);
        await load();
        error.value =
          response.data?.error?.message || "步骤未执行，请核对当前状态。";
      } else
        error.value =
          "执行结果未确认，请重试原步骤；系统会复用原请求，避免重复推进。";
    } finally {
      busy.value = false;
      if (alive && current === generation) void load();
    }
  }
  const percent = computed(() =>
    !data.value
      ? 0
      : data.value.total_m
        ? Math.min(100, (data.value.travelled_m / data.value.total_m) * 100)
        : data.value.phase
          ? 100
          : 0,
  );
  function visible() {
    if (!document.hidden) void load();
    else clearTimeout(timer);
  }
  document.addEventListener("visibilitychange", visible);
  watch(
    () => [scene(), order()],
    () => {
      generation++;
      data.value = undefined;
      pending.value = undefined;
      error.value = "";
      restore();
      void load();
    },
    { immediate: true },
  );
  onScopeDispose(() => {
    alive = false;
    generation++;
    clearTimeout(timer);
    document.removeEventListener("visibilitychange", visible);
  });
  return { data, busy, pending, error, percent, load, send };
}
