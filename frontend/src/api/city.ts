import { get, post, type Types } from "./http";

export type CityState = Types["CityState"];
export type CityDriver = Types["CityDriver"];
const path = (id: string) => "/city/scenarios/" + id;
export const cityApi = {
  capabilities: () => get<Types["MapCapabilities"]>("/city/capabilities"),
  current: () => get<CityState | null>("/city/current"),
  resolve: (name: string) =>
    get<Types["CityCenter"]>("/city/resolve", { name }),
  create: (body: Types["CityCreate"]) =>
    post<CityState>("/city/scenarios", body),
  join: (scenario_id: string) => post<CityState>("/city/join", { scenario_id }),
  leave: () => post<{ left: boolean }>("/city/leave"),
  mode: (id: string, mode: "PLATFORM" | "HALL") =>
    post<CityState>(path(id) + "/mode", { mode }),
  preference: (id: string, mode: "PLATFORM" | "HALL") =>
    post<CityState>(path(id) + "/preference", { mode }),
  automatic: (id: string, automatic: boolean) =>
    post<CityState>(path(id) + "/automatic", { automatic }),
  tick: (id: string) => post<CityState>(path(id) + "/tick"),
  quote: (id: string, body: Types["QuoteRequest"], presetRoute = false) =>
    post<Types["QuoteDTO"]>(
      path(id) + "/quotes" + (presetRoute ? "?preset_route=true" : ""),
      body,
    ),
  book: (id: string, body: Types["CreateOrderRequest"], key: string) =>
    post<Types["OrderDTO"]>(path(id) + "/orders", body, key),
  respond: (id: string, body: Types["CityRespond"], key: string) =>
    post<CityState>(path(id) + "/respond", body, key),
  journey: (id: string | undefined, orderId: string) =>
    get<Types["JourneyDTO"]>(
      id
        ? path(id) + "/journeys/" + encodeURIComponent(orderId)
        : "/city/driver-orders/" + encodeURIComponent(orderId) + "/journey",
    ),
  journeyStep: (
    id: string | undefined,
    body: Types["JourneyStep"],
    key: string,
  ) =>
    post<Types["JourneyDTO"]>(
      id ? path(id) + "/journey-step" : "/city/driver-orders/journey-step",
      body,
      key,
    ),
};

// GCJ02 city centres for offline selection. Other cities resolve through AMap.
export const cities = [
  { name: "杭州", longitude: 120.15507, latitude: 30.274084 },
  { name: "北京", longitude: 116.397428, latitude: 39.90923 },
  { name: "上海", longitude: 121.473701, latitude: 31.230416 },
  { name: "广州", longitude: 113.264385, latitude: 23.129112 },
  { name: "深圳", longitude: 114.057868, latitude: 22.543099 },
  { name: "成都", longitude: 104.066541, latitude: 30.572269 },
  { name: "武汉", longitude: 114.305393, latitude: 30.593099 },
  { name: "天津", longitude: 117.200983, latitude: 39.084158 },
  { name: "南京", longitude: 118.796877, latitude: 32.060255 },
  { name: "南昌", longitude: 115.858197, latitude: 28.682892 },
  { name: "九江", longitude: 115.95356, latitude: 29.66116 },
  { name: "西安", longitude: 108.93977, latitude: 34.341574 },
];
