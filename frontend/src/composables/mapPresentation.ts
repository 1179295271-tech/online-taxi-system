import { computed, shallowRef, watch, type ComputedRef } from "vue";
import { camera } from "../components/mapGeometry";

type Frame = ReturnType<typeof camera>;

// A live route shrinks on every sample. Fit once per journey stage, not per GPS fix.
export function useMapFrame(
  fitted: ComputedRef<Frame>,
  identity: () => string | undefined,
) {
  const anchor = shallowRef<Frame>();
  watch(
    identity,
    (key) => {
      anchor.value = key ? fitted.value : undefined;
    },
    { immediate: true },
  );
  return computed(() => {
    const current = fitted.value;
    return anchor.value
      ? camera(
          anchor.value.center,
          anchor.value.zoom,
          current.width,
          current.height,
        )
      : current;
  });
}

// Keep displaying the previous bitmap until the replacement is ready to paint.
export async function decodeMapImage(blob: Blob) {
  const url = URL.createObjectURL(blob);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    return url;
  } catch (error) {
    URL.revokeObjectURL(url);
    throw error;
  }
}
