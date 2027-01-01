import { expect, it, vi } from "vitest";
import { camera } from "../components/mapGeometry";
import { covers } from "./mapFrames";
vi.mock("../api/map", () => ({ displayPoints: (p: unknown) => p }));
const center = {
  longitude: 120.15,
  latitude: 30.27,
  coord_system: "GCJ02" as const,
};
it("预载范围内拖动无需新底图，跨出边缘、缩放或旋转超出范围才更新", () => {
  const loaded = camera(center, 15, 960, 720);
  expect(covers(loaded, camera(center, 15, 640, 400))).toBe(true);
  expect(covers(loaded, camera(loaded.point(550, 400), 15, 640, 400))).toBe(
    true,
  );
  expect(covers(loaded, camera(loaded.point(740, 400), 15, 640, 400))).toBe(
    false,
  );
  expect(covers(loaded, camera(center, 16, 640, 400))).toBe(false);
  expect(covers(loaded, camera(center, 15, 390, 844))).toBe(false);
});
