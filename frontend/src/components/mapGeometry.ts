import type { MapStop, Point } from "../types/passenger";
import { displayPoints } from "../api/map";

// 与 campus-demo-v1 的教学坐标一致。节点 ID 由 D 按启用路网匹配。
function preset(name: string, longitude: number, latitude: number): MapStop {
  return {
    name,
    longitude,
    latitude,
    coord_system: "GCJ02",
    node_id: null,
    source: "PRESET",
  };
}
export const presets = [
  preset("北门", 117.1, 39.1),
  preset("体育馆", 117.108, 39.1),
  preset("图书馆", 117.104, 39.1),
  preset("教学楼", 117.112, 39.1),
  preset("宿舍区", 117.1, 39.103),
  preset("东门", 117.104, 39.103),
  preset("南门", 117.108, 39.103),
  preset("实验楼", 117.112, 39.103),
  preset("孤立站点", 117.108, 39.106),
];
export function samePoint(a: Point | undefined, b: Point | undefined) {
  return (
    !!a &&
    !!b &&
    a.longitude === b.longitude &&
    a.latitude === b.latitude &&
    a.coord_system === b.coord_system
  );
}

// Web Mercator 仅用于把 GCJ02 点映射到地图画布，不计算距离、时长或价格。
// 高德静态图（scale=1）在 zoom=z 时的世界像素宽度为 512 × 2^z。
const AMAP_BASE_PIXELS = 512;

function world(p: Point) {
  const lat = Math.max(-85.05112878, Math.min(85.05112878, p.latitude));
  return {
    x: p.longitude / 360,
    y: -Math.asinh(Math.tan((lat * Math.PI) / 180)) / (2 * Math.PI),
  };
}
function unproject(x: number, y: number): Point {
  return {
    longitude: +(x * 360).toFixed(6),
    latitude: +(
      (Math.atan(Math.sinh(-2 * Math.PI * y)) * 180) /
      Math.PI
    ).toFixed(6),
    coord_system: "GCJ02",
  };
}
export function viewport(
  points: Point[],
  offset = 0,
  width = 640,
  height = 400,
) {
  const checked = displayPoints(points);
  let left = Infinity,
    right = -Infinity,
    top = Infinity,
    bottom = -Infinity;
  for (const p of checked.length ? checked : [presets[2]]) {
    const { x, y } = world(p);
    left = Math.min(left, x);
    right = Math.max(right, x);
    top = Math.min(top, y);
    bottom = Math.max(bottom, y);
  }
  const center = unproject((left + right) / 2, (top + bottom) / 2);
  const fit = Math.min(
    17,
    Math.floor(
      Math.log2(
        Math.min(
          (width * 0.76) / (right - left),
          (height * 0.675) / (bottom - top),
        ) / AMAP_BASE_PIXELS,
      ),
    ),
  );
  const zoom = Math.max(1, Math.min(17, fit + offset));
  return camera(center, zoom, width, height);
}

// The same projection drives both the provider image and interactive overlays.
export function camera(center: Point, zoom: number, width = 640, height = 400) {
  const mid = world(center);
  const scale = AMAP_BASE_PIXELS * 2 ** zoom;
  return {
    center,
    zoom,
    width,
    height,
    pixel(p: Point) {
      const { x, y } = world(p);
      return {
        x: width / 2 + (x - mid.x) * scale,
        y: height / 2 + (y - mid.y) * scale,
      };
    },
    point(x: number, y: number) {
      return unproject(
        mid.x + (x - width / 2) / scale,
        mid.y + (y - height / 2) / scale,
      );
    },
  };
}

// Keep the previous static image aligned while a new frame loads, even on resize.
export function imagePlacement(
  view: ReturnType<typeof camera>,
  loaded: ReturnType<typeof camera>,
) {
  const ratio = 2 ** (view.zoom - loaded.zoom);
  const center = view.pixel(loaded.center);
  return {
    left: center.x - (loaded.width * ratio) / 2,
    top: center.y - (loaded.height * ratio) / 2,
    width: loaded.width * ratio,
    height: loaded.height * ratio,
  };
}
