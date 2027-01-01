import { beforeEach, expect, it, vi } from "vitest";
import { mapPort } from "../../api/map";
import { currentLocation } from "./currentLocation";
vi.mock("../../api/map", () => ({
  mapPort: { locate: vi.fn(), reverse_geocode: vi.fn() },
}));
beforeEach(() => vi.resetAllMocks());
it("浏览器 WGS84 坐标经高德转换后使用 GCJ02 坐标建立定位结果", async () => {
  const gps = {
    longitude: 117.19,
    latitude: 39.08,
    coord_system: "WGS84" as const,
    accuracy_m: 50,
    collected_at: new Date().toISOString(),
  };
  vi.mocked(mapPort.locate).mockResolvedValue(gps);
  vi.mocked(mapPort.reverse_geocode).mockResolvedValue({
    longitude: 117.2,
    latitude: 39.081,
    coord_system: "GCJ02",
    address: "天津市南开区测试街道",
    source: "AMAP",
  });
  const location = await currentLocation();
  expect(mapPort.reverse_geocode).toHaveBeenCalledWith(gps);
  expect(location.point).toEqual({
    longitude: 117.2,
    latitude: 39.081,
    coord_system: "GCJ02",
  });
  expect(location.city).toBe("天津市");
  expect(location.accuracy).toBe(50);
});
it("拒绝定位时明确提示，不调用高德或伪造当前位置", async () => {
  vi.mocked(mapPort.locate).mockRejectedValue({ code: 1 });
  await expect(currentLocation()).rejects.toThrow("定位权限已拒绝");
  expect(mapPort.reverse_geocode).not.toHaveBeenCalled();
});
it("地址转换失败时不把未转换 GPS 坐标放到地图上", async () => {
  vi.mocked(mapPort.locate).mockResolvedValue({
    longitude: 117.19,
    latitude: 39.08,
    coord_system: "WGS84",
    accuracy_m: 100,
    collected_at: new Date().toISOString(),
  });
  vi.mocked(mapPort.reverse_geocode).mockRejectedValue(new Error("offline"));
  await expect(currentLocation()).rejects.toThrow("高德坐标转换或地址查询失败");
});
