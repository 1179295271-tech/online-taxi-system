import type { Types } from "../../api/http";
import type { components } from "../../types/d01";
import type {
  CreateOrderRequest,
  OrderDTO,
  Point,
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

// D01 的折线只接受坐标，不能直接把带地点名和节点 ID 的 PlaceDTO 发过去。
function coordinates({ longitude, latitude, coord_system }: Point): Point {
  return { longitude, latitude, coord_system };
}

export const quote: QuoteDTO = {
  simulated: true,
  historical_basis_version: "b01-example-v1",
  ...quoteRequest,
  quote_id: "7101",
  expires_at: "2027-01-02T08:02:00+08:00",
  pricing_rule_id: "31",
  route: {
    network_version: "campus-demo-1",
    from_node_id: quoteRequest.origin.node_id,
    to_node_id: quoteRequest.destination.node_id,
    edge_ids: ["501"],
    polyline: [quoteRequest.origin, quoteRequest.destination].map(coordinates),
    distance_m: 1200,
    source: "SELF_DIJKSTRA",
  },
  service_eta: {
    segment_type: "SERVICE",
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
  pickup_note: null,
  quote_id: quote.quote_id,
  type: "IMMEDIATE",
  appointment_at: null,
} satisfies CreateOrderRequest;
export const reservation = {
  pickup_note: null,
  quote_id: "7102",
  type: "RESERVATION",
  appointment_at: "2027-01-02T09:00:00+08:00",
} satisfies CreateOrderRequest;

const position = {
  longitude: 117.181,
  latitude: 39.129,
  coord_system: "GCJ02",
  source: "SIMULATED",
  collected_at: "2027-01-02T08:04:00+08:00",
  received_at: "2027-01-02T08:04:01+08:00",
} satisfies NonNullable<OrderDTO["position"]>;

export const sampleOrder: OrderDTO = {
  pickup_note: null,
  boarding_code: null,
  driver_simulation: false,
  scenario_id: null,
  id: "9007199254740993",
  order_no: "DEMO-20270102-01",
  order_type: immediate.type,
  quote_id: immediate.quote_id,
  status: "IN_TRIP",
  display_status: "行程中",
  version: 5,
  origin: quote.origin,
  destination: quote.destination,
  vehicle_type_id: quote.vehicle_type_id,
  pricing_rule_id: quote.pricing_rule_id,
  promotion_version_id: quote.promotion_version_id,
  created_at: quote.departure_at,
  appointment_at: immediate.appointment_at,
  dispatch_at: quote.departure_at,
  accept_deadline: "2027-01-02T08:05:00+08:00",
  accepted_at: "2027-01-02T08:01:00+08:00",
  arrived_at: "2027-01-02T08:02:00+08:00",
  started_at: "2027-01-02T08:03:00+08:00",
  ended_at: null,
  paid_at: null,
  estimated_end_at: "2027-01-02T08:09:00+08:00",
  driver: {
    id: "7",
    display_name: "陈师傅",
    phone_masked: "199****0002",
    average_score: null,
  },
  vehicle: {
    id: "8",
    vehicle_type_id: quote.vehicle_type_id,
    plate_no: "津A·***01",
  },
  pickup_route: null,
  service_route: quote.route,
  pickup_eta: null,
  service_eta: {
    ...quote.service_eta,
    updated_at: position.collected_at,
    estimated_arrival_at: "2027-01-02T08:09:00+08:00",
  },
  estimated_fare: quote.fare.total,
  estimated_fare_detail: quote.fare,
  actual_fare: null,
  fare_detail: null,
  fare_difference: null,
  actual_distance_m: null,
  actual_duration_s: null,
  payment_status: null,
  review_status: "NOT_AVAILABLE",
  cancel_reason: null,
  simulated: true,
  historical_basis_version: "synthetic-observations-v1",
  status_history: [],
  billing_status: "OBSERVING",
  billing_review_reason: null,
  observation_source: "SIMULATED",
  position,
  position_source: position.source,
  position_updated_at: position.collected_at,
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
} satisfies Types["ErrorResponse"];
export const conflict = {
  error: {
    code: "STATE_CONFLICT",
    message: "订单状态已变化",
    details: {
      order_id: sampleOrder.id,
      status: sampleOrder.status,
      version: sampleOrder.version,
    },
    trace_id: "b01-order",
  },
} satisfies components["schemas"]["StateConflictResponse"];

export const expired = {
  error: {
    code: "QUOTE_CHANGED",
    message: "报价已过期，请重新获取",
    details: {
      quote_id: quote.quote_id,
      reason: "EXPIRED",
      replacement_quote: null,
    },
    trace_id: "b01-expired",
  },
} satisfies components["schemas"]["QuoteChangedResponse"];
