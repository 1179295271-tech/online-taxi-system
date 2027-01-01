import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope } from "vue";
import { useDriverTracking } from "./driverTracking";
import { deviceLocation } from "../components/location";
import { convertPosition, uploadPosition } from "../api/experience";
vi.mock("../components/location", () => ({
  deviceLocation: vi.fn(),
  locationError: () => "拒绝定位",
}));
vi.mock("../api/experience", () => ({
  convertPosition: vi.fn(),
  uploadPosition: vi.fn(),
}));
let scope = effectScope();
const gps = () => ({
  longitude: 117.1,
  latitude: 39.1,
  coord_system: "WGS84" as const,
  accuracy_m: 10,
  collected_at: new Date().toISOString(),
});
beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  scope = effectScope();
  vi.mocked(deviceLocation).mockImplementation(async () => gps());
  vi.mocked(convertPosition).mockResolvedValue({
    longitude: 117.106,
    latitude: 39.101,
    coord_system: "GCJ02",
  });
  vi.mocked(uploadPosition).mockResolvedValue({
    status: "ACCEPTED",
    received_at: new Date().toISOString(),
  });
});
afterEach(() => {
  scope.stop();
  vi.useRealTimers();
});
it("必须主动开启，转换成功后才上传REAL坐标，每5秒继续，停止后不再采集", async () => {
  const tracker = scope.run(() => useDriverTracking())!;
  expect(deviceLocation).not.toHaveBeenCalled();
  tracker.start();
  await vi.advanceTimersByTimeAsync(0);
  expect(uploadPosition).toHaveBeenCalledWith(
    expect.objectContaining({ longitude: 117.106, source: "REAL" }),
  );
  await vi.advanceTimersByTimeAsync(5000);
  expect(uploadPosition).toHaveBeenCalledTimes(2);
  tracker.stop();
  await vi.advanceTimersByTimeAsync(15000);
  expect(uploadPosition).toHaveBeenCalledTimes(2);
});
it("定位精度差或坐标转换失败时不上传未经校验的坐标", async () => {
  vi.mocked(deviceLocation).mockResolvedValue({ ...gps(), accuracy_m: 500 });
  const tracker = scope.run(() => useDriverTracking())!;
  tracker.start();
  await vi.advanceTimersByTimeAsync(0);
  expect(uploadPosition).not.toHaveBeenCalled();
  expect(tracker.status.value).toContain("精度");
  vi.mocked(deviceLocation).mockResolvedValue(gps());
  vi.mocked(convertPosition).mockRejectedValue(new Error("offline"));
  await vi.advanceTimersByTimeAsync(5000);
  expect(uploadPosition).not.toHaveBeenCalled();
});
it("拒绝授权停止重试，停止期间到达的旧定位不得继续上传", async () => {
  vi.mocked(deviceLocation).mockRejectedValue({ code: 1 });
  const tracker = scope.run(() => useDriverTracking())!;
  tracker.start();
  await vi.advanceTimersByTimeAsync(0);
  expect(tracker.enabled.value).toBe(false);
  let finish!: (value: ReturnType<typeof gps>) => void;
  vi.mocked(deviceLocation).mockImplementation(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  tracker.start();
  tracker.stop();
  finish(gps());
  await vi.advanceTimersByTimeAsync(0);
  expect(uploadPosition).not.toHaveBeenCalled();
});
it("开始行程时若采集中，完成当前采样后立即补采基线", async () => {
  let finish!: (value: ReturnType<typeof gps>) => void;
  vi.mocked(deviceLocation).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  const tracker = scope.run(() => useDriverTracking())!;
  tracker.start();
  void tracker.capture();
  finish(gps());
  await vi.advanceTimersByTimeAsync(1);
  expect(uploadPosition).toHaveBeenCalledTimes(2);
});
