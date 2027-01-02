import { beforeEach, afterEach, expect, it, vi } from "vitest";
import { effectScope, ref } from "vue";
import { get, type Types } from "../api/http";
import { sampleRoad, useNearbyVehicles } from "./nearbyVehicles";
vi.mock("../api/http", () => ({ get: vi.fn() }));
let scope = effectScope();
beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  scope = effectScope();
  vi.stubGlobal(
    "document",
    Object.assign(new EventTarget(), { hidden: false }),
  );
});
afterEach(() => {
  scope.stop();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
const origin = {
  longitude: 117.1,
  latitude: 39.1,
  coord_system: "GCJ02" as const,
};
const fleet: Types["NearbyFleet"] = {
  vehicles: [{ id: "2", position: origin, vehicle_type_id: "1" }],
  radius_m: 5000,
  updated_at: new Date().toISOString(),
};
it("未选择起点不请求，选择后只展示服务端车辆，更新失败清空过时供给", async () => {
  const point = ref<typeof origin>();
  vi.mocked(get).mockResolvedValue(fleet);
  const state = scope.run(() => useNearbyVehicles(() => point.value))!;
  await vi.advanceTimersByTimeAsync(0);
  expect(get).not.toHaveBeenCalled();
  point.value = origin;
  await vi.advanceTimersByTimeAsync(0);
  expect(state.vehicles.value).toHaveLength(1);
  vi.mocked(get).mockRejectedValue(new Error("offline"));
  await vi.advanceTimersByTimeAsync(5000);
  expect(state.vehicles.value).toEqual([]);
  expect(state.error.value).toContain("暂未同步");
});
it("旧起点迟到响应不能覆盖新起点的附近车辆", async () => {
  const point = ref(origin);
  let complete!: (v: unknown) => void;
  vi.mocked(get)
    .mockReturnValueOnce(
      new Promise((resolve) => {
        complete = resolve;
      }),
    )
    .mockResolvedValue({ ...fleet, vehicles: [] });
  const state = scope.run(() => useNearbyVehicles(() => point.value))!;
  point.value = { ...origin, longitude: 118 };
  await vi.advanceTimersByTimeAsync(0);
  complete(fleet);
  await vi.advanceTimersByTimeAsync(0);
  expect(state.vehicles.value).toEqual([]);
});

it("沿道路拐弯，到达最后一个点后停留", () => {
  const motion: Types["RoadMotionPoint"][] = [
    { elapsed_s: 0, position: origin, heading: 90 },
    { elapsed_s: 2, position: { ...origin, longitude: 117.101 }, heading: 0 },
    {
      elapsed_s: 4,
      position: { ...origin, longitude: 117.101, latitude: 39.101 },
      heading: 0,
    },
  ];
  expect(sampleRoad(motion, 1).position?.latitude).toBe(origin.latitude);
  expect(sampleRoad(motion, 3).position?.longitude).toBe(117.101);
  expect(sampleRoad(motion, 3).heading).toBe(0);
  expect(sampleRoad(motion, 8).position).toEqual(motion[2]!.position);
});
