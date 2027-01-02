import { expect, it, vi } from "vitest";
import { camera } from "../components/mapGeometry";
import { cachedFrame, covers } from "./mapFrames";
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
it("缩放或平移返回已看过的区域时复用覆盖该视野的图片", () => {
  const frame = camera(center, 15, 960, 720);
  const cached = { frame };
  const entries = new Map([["previous", cached]]);
  const nearby = camera(frame.point(495, 375), 15, 640, 400);
  expect(cachedFrame(entries, "new-center", nearby)).toBe(cached);
  expect(
    cachedFrame(entries, "another-zoom", camera(center, 16, 640, 400)),
  ).toBeUndefined();
});
