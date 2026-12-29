import type { Types } from "../api/http";

// B01 消费端字段清单。C/D 发布 schema 后改用 api.d.ts，不能用这些类型发起正式请求。
export interface Point {
  longitude: number;
  latitude: number;
  coord_system: "GCJ02" | "WGS84";
}

export interface PlaceDTO extends Point {
  name: string;
  node_id: string | null;
}

export interface MapPort {
  locate(): Promise<Point & { accuracy_m: number; collected_at: string }>;
  search(
    keyword: string,
    region: string,
  ): Promise<(PlaceDTO & { source: "AMAP" | "PRESET" })[]>;
  reverse_geocode(point: Point): Promise<string | null>;
  reference_driving(
    origin: PlaceDTO,
    destination: PlaceDTO,
  ): Promise<{
    source: "AMAP";
    polyline: Point[];
    distance_m: number;
    duration_s: number;
  }>;
  to_display_coordinates(points: Point[]): Point[];
}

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

export interface QuoteRequest {
  origin: PlaceDTO;
  destination: PlaceDTO;
  vehicle_type_id: string;
  departure_at: string;
  promotion_version_id: string | null;
}

interface RouteDTO {
  network_version: string;
  edge_ids: string[];
  polyline: Point[];
  distance_m: number;
  source: "SELF_DIJKSTRA";
}

interface EtaDTO {
  duration_s: number;
  estimated_arrival_at: string;
  method: string;
  model_version: string | null;
  updated_at: string;
}

export interface QuoteDTO {
  quote_id: string;
  expires_at: string;
  pricing_rule_id: string;
  promotion_version_id: string | null;
  route: RouteDTO;
  service_eta: EtaDTO;
  fare: {
    base: string;
    distance: string;
    duration: string;
    discount: string;
    rounding_adjustment: string;
    total: string;
  };
}

export type CreateOrderRequest = { quote_id: string } & (
  | { type: "IMMEDIATE"; appointment_at: null }
  | { type: "RESERVATION"; appointment_at: string }
);

// 沿用已经生成的 id、order_no、status、version、actual_fare。
export type OrderDTO = Types["OrderSummary"] & {
  order_type: CreateOrderRequest["type"];
  display_status: string;
  appointment_at: string | null;
  dispatch_at: string;
  accept_deadline: string;
  driver: { display_name: string } | null;
  vehicle: { masked_plate: string } | null;
  pickup_route: RouteDTO | null;
  service_route: RouteDTO | null;
  eta: { pickup: EtaDTO | null; service: EtaDTO | null };
  estimated_fare: string | null;
  fare_difference: string | null;
  payment_status: string | null;
  review_status: string | null;
  position_source: "REAL" | "SIMULATED" | null;
  position_updated_at: string | null;
};
