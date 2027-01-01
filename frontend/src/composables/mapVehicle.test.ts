import { effectScope, nextTick, reactive } from "vue";
import { expect, it, vi } from "vitest";
import { camera } from "../components/mapGeometry";
import { useVehicleStyle } from "./mapVehicle";

vi.mock("../api/map", () => ({ displayPoints: (p: unknown) => p }));
it("连续定位平滑移动，相机变化或位置过期立即对齐", async () => {
  const center = {
    longitude: 120.15,
    latitude: 30.27,
    coord_system: "GCJ02" as const,
  };
  const props = reactive({
    position: center,
    frame: camera(center, 15),
    stale: false,
  });
  const scope = effectScope();
  const style = scope.run(() => useVehicleStyle(props))!;
  expect(style.value.transition).toBe("none");
  props.position = { ...center, longitude: 120.151 };
  await nextTick();
  expect(style.value.transition).toBe("transform 2400ms linear");
  const target = style.value.transform;
  props.frame = camera(center, 16);
  await nextTick();
  expect(style.value.transition).toBe("none");
  expect(style.value.transform).not.toBe(target);
  props.position = { ...center, longitude: 120.152 };
  await nextTick();
  expect(style.value.transition).toBe("transform 2400ms linear");
  props.stale = true;
  await nextTick();
  expect(style.value.transition).toBe("none");
  props.stale = false;
  await nextTick();
  expect(style.value.transition).toBe("none");
  scope.stop();
});
