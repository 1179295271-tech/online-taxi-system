import { beforeEach, expect, it, vi } from "vitest";
import { mapPort, convertDevicePoint } from "../../api/map";
import { currentLocation } from "./currentLocation";
vi.mock("../../api/map", () => ({
  convertDevicePoint: vi.fn(),
  mapPort: { locate: vi.fn(), reverse_geocode: vi.fn() },
}));
beforeEach(() => vi.resetAllMocks());
it.each([
  ["天津市南开区测试街道", "天津市"],
  ["浙江省杭州市测试街道", "杭州市"],
  ["广西壮族自治区南宁市测试街道", "南宁市"],
])("设备位置转换成地图点并提取 %s 的城市", async (address, city) => {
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
    address,
    source: "AMAP",
  });
  const location = await currentLocation();
  expect(mapPort.reverse_geocode).toHaveBeenCalledWith(gps);
  expect(location.point).toEqual({
    longitude: 117.2,
    latitude: 39.081,
    coord_system: "GCJ02",
  });
  expect(location.city).toBe(city);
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
  vi.mocked(convertDevicePoint).mockRejectedValueOnce(new Error("offline"));
  await expect(currentLocation()).rejects.toThrow("精度约 100 米");
  vi.mocked(convertDevicePoint).mockResolvedValueOnce({
    longitude: 117.2,
    latitude: 39.081,
    coord_system: "GCJ02",
  });
  const result = await currentLocation();
  expect(result.name).toContain("地址待核对");
  expect(result.point.longitude).toBe(117.2);
  expect(result.city).toBeUndefined();
});
