import { computed, onScopeDispose, ref, watch } from "vue";
import { get, type Types } from "../api/http";
import type { Point } from "../types/passenger";

export function useNearbyVehicles(origin: () => Point | undefined) {
  const data = ref<Types["NearbyFleet"]>(),
    error = ref("");
  const elapsed = ref(0);
  let animation: ReturnType<typeof setInterval> | undefined;
  function stopAnimation() {
    clearInterval(animation);
    elapsed.value = 0;
  }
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
        stopAnimation();
        data.value = result;
        if (result.experience?.some((car) => car.motion?.length)) {
          const received = performance.now();
          animation = setInterval(() => {
            elapsed.value = (performance.now() - received) / 1000;
            if (elapsed.value >= 7) clearInterval(animation);
          }, 80);
        }
        error.value = "";
      }
    } catch {
      if (alive && generation === current) {
        stopAnimation();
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
      stopAnimation();
      data.value = undefined;
      void load();
    },
    { immediate: true },
  );
  const visible = () => {
    if (!document.hidden) void load();
    else {
      generation++;
      clearInterval(animation);
      clearTimeout(timer);
    }
  };
  document.addEventListener("visibilitychange", visible);
  onScopeDispose(() => {
    alive = false;
    clearInterval(animation);
    generation++;
    clearTimeout(timer);
    document.removeEventListener("visibilitychange", visible);
  });
  const vehicles = computed(
    () =>
      data.value?.experience?.map((v) => ({
        ...v,
        ...sampleRoad(v.motion, elapsed.value),
        roadMotion: true,
        state: "IDLE" as const,
      })) ??
      data.value?.vehicles?.map((v) => ({
        ...v,
        name: "附近车辆",
        state: "IDLE" as const,
      })) ??
      [],
  );
  return { data, vehicles, error };
}

export function sampleRoad(
  motion: Types["ExperienceVehicle"]["motion"],
  seconds: number,
) {
  if (!motion?.length) return {};
  const next = motion.findIndex((point) => point.elapsed_s > seconds);
  const a = motion[next < 0 ? motion.length - 1 : Math.max(0, next - 1)]!;
  const b = next >= 0 ? motion[next] : undefined;
  if (!b || a === b) return { position: a.position, heading: a.heading };
  const fraction = (seconds - a.elapsed_s) / (b.elapsed_s - a.elapsed_s);
  return {
    position: {
      coord_system: a.position.coord_system,
      longitude:
        a.position.longitude +
        fraction * (b.position.longitude - a.position.longitude),
      latitude:
        a.position.latitude +
        fraction * (b.position.latitude - a.position.latitude),
    },
    heading: a.heading,
  };
}
