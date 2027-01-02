import type { camera } from "../components/mapGeometry";

type Frame = ReturnType<typeof camera>;

export function cachedFrame<T extends { frame: Frame }>(
  entries: Map<string, T>,
  key: string,
  view: Frame,
) {
  return (
    entries.get(key) ??
    [...entries.values()].reverse().find((entry) => covers(entry.frame, view))
  );
}

// Reuse an oversized image while panning inside it; zoom feedback is immediate.
export function covers(loaded: Frame, view: Frame) {
  if (loaded.zoom !== view.zoom) return false;
  return [
    [0, 0],
    [view.width, view.height],
  ].every(([x, y]) => {
    const p = loaded.pixel(view.point(x, y));
    return (
      p.x >= 16 &&
      p.y >= 16 &&
      p.x <= loaded.width - 16 &&
      p.y <= loaded.height - 16
    );
  });
}
