import { computed, ref, watch } from "vue";
import type { Point } from "../types/passenger";
import type { camera } from "../components/mapGeometry";

export function useVehicleStyle(props: {
  position: Point;
  frame: ReturnType<typeof camera>;
  stale?: boolean;
}) {
  const smooth = ref(false);
  const frameKey = computed(() =>
    JSON.stringify([
      props.frame.center,
      props.frame.zoom,
      props.frame.width,
      props.frame.height,
    ]),
  );
  watch(
    () =>
      [
        props.position.longitude,
        props.position.latitude,
        frameKey.value,
        props.stale,
      ] as const,
    (next, previous) => {
      // Native compositor animation keeps polling out of the animation loop.
      // Camera gestures and stale fixes must remain immediate and aligned with roads.
      smooth.value =
        !!previous && next[2] === previous[2] && !props.stale && !previous[3];
    },
    { immediate: true },
  );
  return computed(() => {
    const p = props.frame.pixel(props.position);
    return {
      transform: `translate3d(${(p.x / props.frame.width) * 100}%, ${(p.y / props.frame.height) * 100}%, 0)`,
      transition: smooth.value ? "transform 2400ms linear" : "none",
    };
  });
}
