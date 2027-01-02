import type { MapPort } from "../types/passenger";

export const locate: MapPort["locate"] = () => deviceLocation(30000);
export function deviceLocation(maximumAge = 0): ReturnType<MapPort["locate"]> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error("浏览器不支持定位"));
    navigator.geolocation.getCurrentPosition(
      ({ coords, timestamp }) =>
        resolve({
          longitude: coords.longitude,
          latitude: coords.latitude,
          coord_system: "WGS84",
          accuracy_m: coords.accuracy,
          collected_at: new Date(timestamp).toISOString(),
        }),
      reject,
      { timeout: 10000, enableHighAccuracy: true, maximumAge },
    );
  });
}

export function locationError(error: unknown) {
  switch ((error as GeolocationPositionError | null)?.code) {
    case 1:
      return "定位权限已拒绝，请手动选择上车点，或在浏览器网站权限中允许定位。";
    case 2:
      return "设备暂未提供位置，请检查系统定位服务或手动选择上车点。";
    case 3:
      return "定位超时，请重试或手动选择上车点。";
    default:
      return "当前无法获取设备位置，请手动选择上车点。";
  }
}
