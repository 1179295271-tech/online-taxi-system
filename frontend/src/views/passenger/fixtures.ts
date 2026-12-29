import type { Types } from "../../api/http";
import type {
  CreateOrderRequest,
  OrderDTO,
  Promotion,
  QuoteDTO,
  QuoteRequest,
  VehicleType,
} from "../../types/passenger";

// 固定时钟的契约样例，禁止作为真实下单参数或 HTTP 请求失败后的兜底结果。
export const vehicles = [
  { id: "11", code: "DEMO", name: "模拟快车" },
] satisfies VehicleType[];
export const promotions = [
  { promotion_version_id: "21", name: "校园出行券", condition: "满 20 元可用" },
] satisfies Promotion[];

export const quoteRequest = {
  origin: {
    name: "北门",
    node_id: "101",
    longitude: 117.18,
    latitude: 39.13,
    coord_system: "GCJ02",
  },
  destination: {
    name: "图书馆",
    node_id: "102",
    longitude: 117.19,
    latitude: 39.125,
    coord_system: "GCJ02",
  },
  vehicle_type_id: vehicles[0].id,
  departure_at: "2027-01-02T08:00:00+08:00",
  promotion_version_id: null,
} satisfies QuoteRequest;

export const quote: QuoteDTO = {
  quote_id: "7101",
  expires_at: "2027-01-02T08:02:00+08:00",
  pricing_rule_id: "31",
  promotion_version_id: null,
  route: {
    network_version: "campus-demo-1",
    edge_ids: ["501"],
    polyline: [quoteRequest.origin, quoteRequest.destination],
    distance_m: 1200,
    source: "SELF_DIJKSTRA",
  },
  service_eta: {
    duration_s: 300,
    estimated_arrival_at: "2027-01-02T08:05:00+08:00",
    method: "HISTORICAL",
    model_version: null,
    updated_at: quoteRequest.departure_at,
  },
  fare: {
    base: "8.00",
    distance: "0.00",
    duration: "0.00",
    discount: "0.00",
    rounding_adjustment: "0.00",
    total: "8.00",
  },
};

export const immediate = {
  quote_id: quote.quote_id,
  type: "IMMEDIATE",
  appointment_at: null,
} satisfies CreateOrderRequest;
export const reservation = {
  quote_id: "7102",
  type: "RESERVATION",
  appointment_at: "2027-01-02T09:00:00+08:00",
} satisfies CreateOrderRequest;

export const sampleOrder: OrderDTO = {
  id: "9007199254740993",
  order_no: "DEMO-20270102-01",
  order_type: immediate.type,
  status: "IN_TRIP",
  display_status: "行程中",
  version: 5,
  appointment_at: null,
  dispatch_at: quoteRequest.departure_at,
  accept_deadline: "2027-01-02T08:05:00+08:00",
  driver: { display_name: "陈师傅" },
  vehicle: { masked_plate: "津A·***01" },
  pickup_route: null,
  service_route: quote.route,
  eta: {
    pickup: null,
    service: {
      ...quote.service_eta,
      updated_at: "2027-01-02T08:04:00+08:00",
      estimated_arrival_at: "2027-01-02T08:09:00+08:00",
    },
  },
  estimated_fare: quote.fare.total,
  actual_fare: null,
  fare_difference: null,
  payment_status: null,
  review_status: null,
  position_source: "SIMULATED",
  position_updated_at: "2027-01-02T08:04:00+08:00",
};

export const emptyHistory: Types["Page_OrderSummary_"] = {
  page: 1,
  page_size: 20,
  total: 0,
  items: [],
};
export const unavailable = {
  error: {
    code: "ROUTE_UNAVAILABLE",
    message: "路线暂不可用，请稍后重试",
    details: {},
    trace_id: "b01-route",
  },
};
export const conflict = {
  error: {
    code: "STATE_CONFLICT",
    message: "订单状态已变化",
    details: { status: sampleOrder.status, version: sampleOrder.version },
    trace_id: "b01-order",
  },
};
