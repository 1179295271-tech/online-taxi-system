import { mapPort } from "../../api/map";
import { locationError } from "../../components/location";

export async function currentLocation() {
  let position: Awaited<ReturnType<typeof mapPort.locate>>;
  try {
    position = await mapPort.locate();
  } catch (error) {
    throw new Error(locationError(error));
  }
  let address: Awaited<ReturnType<typeof mapPort.reverse_geocode>>;
  try {
    address = await mapPort.reverse_geocode(position);
  } catch {
    throw new Error(
      "已获取浏览器位置，但高德坐标转换或地址查询失败，请重试或手动选城。",
    );
  }
  return {
    point: {
      longitude: address.longitude,
      latitude: address.latitude,
      coord_system: "GCJ02" as const,
    },
    name: address.address?.slice(0, 100) || "当前位置上车点",
    city: address.address?.includes("市")
      ? address.address.split("市")[0] + "市"
      : "当前位置",
    accuracy: position.accuracy_m,
  };
}
