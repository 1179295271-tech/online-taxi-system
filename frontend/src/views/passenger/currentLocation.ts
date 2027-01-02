import { convertDevicePoint, mapPort } from "../../api/map";
import { locationError } from "../../components/location";

export class UnconvertedLocation extends Error {
  constructor(readonly position: Awaited<ReturnType<typeof mapPort.locate>>) {
    super(
      "设备已定位，精度约 " +
        Math.ceil(position.accuracy_m) +
        " 米。地图坐标转换暂不可用，请选择常用地址或手动输入上车点。",
    );
  }
}

export function addressCity(address?: string | null) {
  return address?.replace(/^.*?(?:省|自治区)/, "").match(/^[^市]+市/)?.[0];
}

export async function currentLocation() {
  let position: Awaited<ReturnType<typeof mapPort.locate>>;
  try {
    position = await mapPort.locate();
  } catch (error) {
    throw new Error(locationError(error));
  }
  try {
    const address = await mapPort.reverse_geocode(position);
    const city = addressCity(address.address);
    return {
      point: {
        longitude: address.longitude,
        latitude: address.latitude,
        coord_system: address.coord_system,
      },
      name: address.address?.slice(0, 100) || "当前位置（请核对）",
      city,
      accuracy: position.accuracy_m,
      collectedAt: position.collected_at,
    };
  } catch {
    try {
      const point = await convertDevicePoint(position);
      return {
        point,
        name: "当前位置（地址待核对）",
        city: undefined,
        accuracy: position.accuracy_m,
        collectedAt: position.collected_at,
      };
    } catch {
      throw new UnconvertedLocation(position);
    }
  }
}
