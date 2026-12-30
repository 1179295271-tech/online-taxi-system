import type { LocationQuery } from "vue-router";
import type { OrderFilters } from "../../api/order";
import type { Types } from "../../api/http";
import { orderLabels, pageNumber } from "./trip";

type Status = Types["OrderStatus"];
type OrderType = Types["OrderType"];
export type HistorySearch = {
  status: Status | "";
  start: string;
  end: string;
  type: OrderType | "";
};

function date(value: unknown) {
  if (
    typeof value !== "string" ||
    !/^\d{4}-\d\d-\d\d$/.test(value) ||
    value.startsWith("0000")
  )
    return "";
  const time = Date.parse(value);
  return Number.isFinite(time) && new Date(time).toISOString().startsWith(value)
    ? value
    : "";
}

function kind(value: unknown): OrderType | "" {
  return value === "IMMEDIATE" || value === "RESERVATION" ? value : "";
}

export function historySearch(query: LocationQuery): HistorySearch {
  return {
    status:
      typeof query.status === "string" &&
      Object.hasOwn(orderLabels, query.status)
        ? (query.status as Status)
        : "",
    start: date(query.start),
    end: date(query.end),
    type: kind(query.type),
  };
}

export function historyQuery(search: HistorySearch, page = 1) {
  return {
    page: String(page),
    status: search.status || undefined,
    start: search.start || undefined,
    end: search.end || undefined,
    type: search.type || undefined,
  };
}

export function historyFilters(query: LocationQuery): OrderFilters {
  const { start, end, status, type } = historySearch(query);
  // 日期包含结束日，API 的右端点是次日北京时间零点。
  const midnight = (day: string) => Date.parse(day + "T00:00:00+08:00");
  return {
    page: pageNumber(query.page),
    status: status || undefined,
    order_type: type || undefined,
    from: start ? new Date(midnight(start)).toISOString() : undefined,
    to: end ? new Date(midnight(end) + 86400000).toISOString() : undefined,
  };
}
