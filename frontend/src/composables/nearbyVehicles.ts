import { computed, onScopeDispose, ref, watch } from "vue";
import { get, type Types } from "../api/http";
import type { Point } from "../types/passenger";

export function useNearbyVehicles(origin: () => Point | undefined) {
  const data = ref<Types["NearbyFleet"]>(),
    error = ref("");
  let alive = true,
    generation = 0,
    timer: ReturnType<typeof setTimeout>;
  async function load() {
    clearTimeout(timer);
    const point = origin(),
      current = ++generation;
    if (!point || document.hidden || !alive) return;
    try {
      const result = await get<Types["NearbyFleet"]>("/map/nearby-vehicles", {
        longitude: point.longitude,
        latitude: point.latitude,
      });
      if (alive && generation === current) {
        data.value = result;
        error.value = "";
      }
    } catch {
      if (alive && generation === current) {
        data.value = undefined;
        error.value = "附近车辆暂未同步，请稍后重试";
      }
    } finally {
      if (alive && generation === current)
        timer = setTimeout(() => void load(), 5000);
    }
  }
  watch(
    () => [origin()?.longitude, origin()?.latitude],
    () => {
      data.value = undefined;
      void load();
    },
    { immediate: true },
  );
  const visible = () => {
    if (!document.hidden) void load();
    else {
      generation++;
      clearTimeout(timer);
    }
  };
  document.addEventListener("visibilitychange", visible);
  onScopeDispose(() => {
    alive = false;
    generation++;
    clearTimeout(timer);
    document.removeEventListener("visibilitychange", visible);
  });
  const vehicles = computed(
    () =>
      data.value?.experience?.map((v) => ({ ...v, state: "IDLE" as const })) ??
      data.value?.vehicles?.map((v) => ({
        ...v,
        name: "附近车辆",
        state: "IDLE" as const,
      })) ??
      [],
  );
  return { data, vehicles, error };
}
