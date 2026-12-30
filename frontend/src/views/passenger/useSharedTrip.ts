import { onScopeDispose, ref, shallowRef, watch } from "vue";
import type { Types } from "../../api/http";
import { publicTrip } from "../../api/passengerServices";
import { orderFailure } from "./orderCommand";

export function useSharedTrip(hash: () => string) {
  const data = shallowRef<Types["PublicTrip"]>();
  const loading = ref(false);
  const invalid = ref(false);
  const failed = ref(false);
  let generation = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let expiry: ReturnType<typeof setTimeout> | undefined;
  function clear() {
    generation++;
    clearTimeout(timer);
    clearTimeout(expiry);
    data.value = undefined;
    loading.value = failed.value = invalid.value = false;
  }
  async function refresh() {
    if (document.hidden || loading.value) return;
    const token = hash().slice(1);
    if (!/^[A-Za-z0-9_-]{43}$/.test(token)) {
      invalid.value = true;
      return;
    }
    clearTimeout(timer);
    const current = ++generation;
    loading.value = true;
    try {
      const result = await publicTrip(token);
      if (current !== generation) return;
      const remaining = Date.parse(result.expires_at) - Date.now();
      clearTimeout(expiry);
      if (!(remaining > 0)) {
        clear();
        invalid.value = true;
        return;
      }
      data.value = result;
      failed.value = false;
      expiry = setTimeout(
        () => {
          clear();
          invalid.value = true;
        },
        Math.min(remaining, 86400000),
      );
    } catch (e) {
      if (current !== generation) return;
      data.value = undefined;
      invalid.value = orderFailure(e).unavailable;
      failed.value = !invalid.value;
    } finally {
      if (current === generation) {
        loading.value = false;
        if (!invalid.value) timer = setTimeout(refresh, 15000);
      }
    }
  }
  function resume() {
    clear();
    if (!document.hidden) void refresh();
  }
  watch(hash, resume, { immediate: true, flush: "sync" });
  document.addEventListener("visibilitychange", resume);
  onScopeDispose(() => {
    clear();
    document.removeEventListener("visibilitychange", resume);
  });
  return { data, invalid, failed, loading, refresh };
}
