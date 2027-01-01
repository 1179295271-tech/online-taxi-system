import { afterEach, expect, it, vi } from "vitest";
import { computed, effectScope, nextTick, ref } from "vue";
import { camera } from "../components/mapGeometry";
import { useMapNavigation } from "./mapNavigation";
import { decodeMapImage, useMapFrame } from "./mapPresentation";

vi.mock("../api/map", () => ({ displayPoints: (p: unknown) => p }));
afterEach(() => vi.unstubAllGlobals());
const center = {
  longitude: 120.15,
  latitude: 30.27,
  coord_system: "GCJ02" as const,
};

it("连续定位和剩余路线变化保留相机与手动缩放，新行程阶段才重新适配", async () => {
  const scope = effectScope();
  const fit = ref(camera(center, 15));
  const stage = ref("order-1:PICKUP");
  const map = scope.run(() =>
    useMapNavigation(
      useMapFrame(
        computed(() => fit.value),
        () => stage.value,
      ),
    ),
  )!;
  for (let sample = 1; sample <= 10; sample++) {
    fit.value = camera(
      { ...center, longitude: center.longitude + sample * 0.001 },
      17,
    );
    await nextTick();
    expect(map.view.value.center).toEqual(center);
    expect(map.view.value.zoom).toBe(15);
  }
  map.zoomBy(-1);
  fit.value = camera({ ...center, latitude: 30.28 }, 16, 390, 700);
  await nextTick();
  expect(map.view.value.center).toEqual(center);
  expect(map.view.value.zoom).toBe(14);
  expect(map.view.value.width).toBe(390);
  expect(map.view.value.height).toBe(700);
  stage.value = "order-1:SERVICE";
  await nextTick();
  map.reset();
  expect(map.view.value.center.latitude).toBe(30.28);
  expect(map.view.value.zoom).toBe(16);
  scope.stop();
});

it("普通选点地图仍随起终点和路线适配视角", async () => {
  const scope = effectScope();
  const fit = ref(camera(center, 15));
  const frame = scope.run(() =>
    useMapFrame(
      computed(() => fit.value),
      () => undefined,
    ),
  )!;
  fit.value = camera({ ...center, longitude: 121 }, 12);
  await nextTick();
  expect(frame.value.center.longitude).toBe(121);
  expect(frame.value.zoom).toBe(12);
  scope.stop();
});

it("新底图解码完成前不发布URL，解码失败释放URL供旧图继续显示", async () => {
  let resolve!: () => void;
  const revoke = vi.fn();
  const decode = vi.fn(
    () =>
      new Promise<void>((done) => {
        resolve = done;
      }),
  );
  vi.stubGlobal(
    "Image",
    class {
      src = "";
      decode = decode;
    },
  );
  vi.stubGlobal("URL", {
    createObjectURL: () => "blob:ready",
    revokeObjectURL: revoke,
  });
  let ready = false;
  const loading = decodeMapImage(new Blob()).then((url) => {
    ready = true;
    return url;
  });
  await Promise.resolve();
  expect(ready).toBe(false);
  resolve();
  expect(await loading).toBe("blob:ready");
  expect(revoke).not.toHaveBeenCalled();
  decode.mockRejectedValueOnce(new Error("invalid image"));
  await expect(decodeMapImage(new Blob())).rejects.toThrow("invalid image");
  expect(revoke).toHaveBeenCalledWith("blob:ready");
});
