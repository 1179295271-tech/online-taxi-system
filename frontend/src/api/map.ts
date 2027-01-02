import { get, mapImage, type Types } from "./http";
import { locate } from "../components/location";
import type { MapPort, Point } from "../types/passenger";

export function coords({ longitude, latitude, coord_system }: Point): Point {
  return { longitude, latitude, coord_system };
}

export function displayPoints(points: Point[]) {
  if (
    points.some(
      (p) =>
        p.coord_system !== "GCJ02" ||
        !Number.isFinite(p.longitude) ||
        Math.abs(p.longitude) > 180 ||
        !Number.isFinite(p.latitude) ||
        Math.abs(p.latitude) > 90,
    )
  )
    throw new Error("地图需使用有效的 GCJ02 坐标，请重新选点。");
  return points.map(coords);
}

export async function convertDevicePoint(point: Point) {
  const converted = await get<Types["MapPoint"]>(
    "/map/coordinates",
    coords(point),
  );
  displayPoints([converted]);
  return converted;
}

export const listMapCities = () => get<Types["MapCity"][]>("/map/cities");

export const mapPort: MapPort = {
  locate,
  async search(keyword, region) {
    const candidates = await get<Types["MapCandidate"][]>("/map/search", {
      keyword,
      region,
    });
    displayPoints(candidates);
    return candidates.map((p) => ({
      ...p,
      node_id: null,
      collected_at: new Date().toISOString(),
    }));
  },
  async reverse_geocode(point) {
    const result = await get<Types["MapAddress"]>(
      "/map/reverse-geocode",
      coords(point),
    );
    displayPoints([result]);
    return result;
  },
  async reference_driving(origin, destination) {
    displayPoints([origin, destination]);
    const route = await get<Types["ReferenceDriving"]>(
      "/map/reference-driving",
      {
        origin_lng: origin.longitude,
        origin_lat: origin.latitude,
        destination_lng: destination.longitude,
        destination_lat: destination.latitude,
        coord_system: origin.coord_system,
      },
    );
    displayPoints(route.polyline);
    return route;
  },
  static_map(center, zoom, size) {
    displayPoints([center]);
    return mapImage({ ...coords(center), zoom, ...size });
  },
  to_display_coordinates: displayPoints,
};
