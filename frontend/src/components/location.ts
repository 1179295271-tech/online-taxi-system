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
  return (error as GeolocationPositionError | null)?.code === 1
    ? "定位权限已拒绝，请手动选择上车点。"
    : "暂时无法定位，请手动选择上车点。";
}
