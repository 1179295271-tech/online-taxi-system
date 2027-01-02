import { computed, ref, type ComputedRef } from "vue";
import { camera } from "../components/mapGeometry";
import type { Point } from "../types/passenger";

type Frame = ReturnType<typeof camera>;
type Pixel = { x: number; y: number };

export function useMapNavigation(fitted: ComputedRef<Frame>) {
  const manual = ref<{ center: Point; zoom: number }>();
  const dragging = ref(false);
  const view = computed(() => {
    const base = fitted.value;
    // Reuse fitted dimensions after a mobile rotation or container resize.
    return manual.value
      ? camera(manual.value.center, manual.value.zoom, base.width, base.height)
      : base;
  });
  const pointers = new Map<number, Pixel>();
  let start: { frame: Frame; points: Pixel[] } | undefined;
  let moved = false;
  function rebase() {
    start = { frame: view.value, points: [...pointers.values()] };
  }
  function begin(id: number, p: Pixel) {
    if (!pointers.size) moved = false;
    pointers.set(id, p);
    dragging.value = true;
    rebase();
  }
  function move(id: number, p: Pixel) {
    if (!pointers.has(id) || !start) return;
    pointers.set(id, p);
    const points = [...pointers.values()];
    const a = start.points;
    const midpoint = (ps: Pixel[]) =>
      ps.length > 1
        ? { x: (ps[0].x + ps[1].x) / 2, y: (ps[0].y + ps[1].y) / 2 }
        : ps[0];
    const from = midpoint(a),
      to = midpoint(points);
    const distance = (ps: Pixel[]) =>
      Math.hypot(ps[0].x - ps[1].x, ps[0].y - ps[1].y);
    const delta = Math.hypot(to.x - from.x, to.y - from.y);
    let zoom = start.frame.zoom;
    if (a.length > 1 && points.length > 1 && distance(a) > 0) {
      zoom = Math.max(
        1,
        Math.min(
          17,
          zoom +
            Math.round(Math.log2(Math.max(1, distance(points)) / distance(a))),
        ),
      );
    }
    if (delta > 3 || zoom !== start.frame.zoom) moved = true;
    if (!moved) return;
    const frame = camera(
      start.frame.center,
      zoom,
      start.frame.width,
      start.frame.height,
    );
    const anchor = frame.pixel(start.frame.point(from.x, from.y));
    manual.value = {
      zoom,
      center: frame.point(
        frame.width / 2 + anchor.x - to.x,
        frame.height / 2 + anchor.y - to.y,
      ),
    };
  }
  function end(id: number) {
    pointers.delete(id);
    if (pointers.size) rebase();
    else {
      dragging.value = false;
      start = undefined;
    }
    return moved;
  }
  function zoomBy(delta: number, at?: Pixel) {
    const before = view.value;
    const zoom = Math.max(1, Math.min(17, before.zoom + delta));
    if (zoom === before.zoom) return;
    const next = camera(before.center, zoom, before.width, before.height);
    const target = at ?? { x: before.width / 2, y: before.height / 2 };
    const anchor = next.pixel(before.point(target.x, target.y));
    manual.value = {
      zoom,
      center: next.point(
        next.width / 2 + anchor.x - target.x,
        next.height / 2 + anchor.y - target.y,
      ),
    };
  }
  function reset(point?: Point) {
    manual.value = point
      ? { center: point, zoom: Math.max(14, fitted.value.zoom) }
      : undefined;
  }
  function centerOn(center: Point) {
    manual.value = { center, zoom: view.value.zoom };
  }
  return { centerOn, view, dragging, begin, move, end, zoomBy, reset };
}
