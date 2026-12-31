import type { Types } from "../api/http";
import type { components } from "./d01";

// D01 发布的契约独立于已上线的 api.d.ts，不代表对应 HTTP 接口已开放。
type D01 = components["schemas"];
export type Point = D01["PointDTO"];
export type PlaceDTO = D01["PlaceDTO"];
export type QuoteRequest = D01["QuoteRequest"];
export type QuoteDTO = D01["QuoteDTO"];
export type OrderDTO = D01["OrderDTO"];
export type EtaDTO = D01["EtaDTO"];

// 保留后端跨字段校验的约束，防止即时单带预约时间或预约单漏填时间。
export type CreateOrderRequest = D01["CreateOrderRequest"] &
  (
    | { type: "IMMEDIATE"; appointment_at: null }
    | { type: "RESERVATION"; appointment_at: string }
  );

export type MapStop = PlaceDTO & {
  coord_system: "GCJ02";
  source: "AMAP" | "PRESET" | "MANUAL";
  address?: string | null;
  collected_at?: string;
};

export interface MapPort {
  locate(): Promise<Point & { accuracy_m: number; collected_at: string }>;
  search(keyword: string, region: string): Promise<MapStop[]>;
  reverse_geocode(point: Point): Promise<Types["MapAddress"]>;
  reference_driving(
    origin: Point,
    destination: Point,
  ): Promise<Types["ReferenceDriving"]>;
  static_map(
    center: Point,
    zoom: number,
    size?: { width: number; height: number },
  ): Promise<Blob>;
  to_display_coordinates(points: Point[]): Point[];
}

// B01 固定样例使用精简字段。实时车型直接消费 C02 VehicleTypeDTO。
export interface VehicleType {
  id: string;
  code: string;
  name: string;
}
export interface Promotion {
  promotion_version_id: string;
  name: string;
  condition: string;
}
