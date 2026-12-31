import { computed, ref } from "vue";
import { expect, it, vi } from "vitest";
import { camera, imagePlacement } from "../components/mapGeometry";
import { useMapNavigation } from "./mapNavigation";

vi.mock("../api/map", () => ({ displayPoints: (points: unknown) => points }));
const center = {
  longitude: 117.2,
  latitude: 39.08,
  coord_system: "GCJ02" as const,
};
function setup() {
  const size = ref({ width: 640, height: 400 });
  const fitted = computed(() =>
    camera(center, 13, size.value.width, size.value.height),
  );
  return { ...useMapNavigation(fitted), size };
}
it("拖动时坐标随底图移动，拖动完成不会作为选点，轻点仍可选点", () => {
  const map = setup();
  map.begin(1, { x: 200, y: 160 });
  map.move(1, { x: 280, y: 200 });
  const marker = map.view.value.pixel(center);
  expect(marker.x).toBeCloseTo(400, 1);
  expect(marker.y).toBeCloseTo(240, 1);
  expect(map.end(1)).toBe(true);
  expect(map.dragging.value).toBe(false);
  map.begin(2, { x: 200, y: 160 });
  map.move(2, { x: 201, y: 161 });
  expect(map.end(2)).toBe(false);
});
it("滚轮以光标位置为缩放中心，缩放到边界时停止", () => {
  const map = setup();
  const anchor = map.view.value.point(100, 90);
  map.zoomBy(1, { x: 100, y: 90 });
  expect(map.view.value.zoom).toBe(14);
  expect(map.view.value.pixel(anchor).x).toBeCloseTo(100, 1);
  expect(map.view.value.pixel(anchor).y).toBeCloseTo(90, 1);
  for (let i = 0; i < 30; i++) map.zoomBy(1);
  expect(map.view.value.zoom).toBe(17);
  for (let i = 0; i < 30; i++) map.zoomBy(-1);
  expect(map.view.value.zoom).toBe(1);
});
it("双指捏合缩放，松开一根手指后仍能平移，重新居中和尺寸变化有效", () => {
  const map = setup();
  map.begin(1, { x: 200, y: 200 });
  map.begin(2, { x: 300, y: 200 });
  map.move(2, { x: 400, y: 200 });
  expect(map.view.value.zoom).toBe(14);
  expect(map.end(2)).toBe(true);
  expect(map.dragging.value).toBe(true);
  map.move(1, { x: 220, y: 200 });
  expect(map.end(1)).toBe(true);
  map.size.value = { width: 390, height: 700 };
  expect(map.view.value.width).toBe(390);
  map.reset(center);
  expect(map.view.value.pixel(center)).toEqual({ x: 195, y: 350 });
  map.reset();
  expect(map.view.value.zoom).toBe(13);
});

it("新底图加载前，旧底图的道路点与标记在拖动、缩放和横竖屏变化后保持对齐", () => {
  const loaded = camera(center, 13, 640, 400);
  const landmark = loaded.point(230, 120);
  const original = loaded.pixel(landmark);
  for (const view of [
    camera(loaded.point(360, 170), 13, 640, 400),
    camera(loaded.point(360, 170), 15, 640, 400),
    camera(center, 12, 390, 844),
    camera(center, 14, 640, 320),
  ]) {
    const image = imagePlacement(view, loaded);
    const marker = view.pixel(landmark);
    expect(image.left + (original.x / loaded.width) * image.width).toBeCloseTo(
      marker.x,
      6,
    );
    expect(image.top + (original.y / loaded.height) * image.height).toBeCloseTo(
      marker.y,
      6,
    );
  }
});
