import type { Types } from "../../api/http";
import type { EtaDTO as PlannedEtaDTO } from "../../types/passenger";
type EtaDTO = Omit<PlannedEtaDTO, "method"> & { method: Types["EtaMethod"] };

export const orderLabels: Record<Types["OrderStatus"], string> = {
  SCHEDULED: "预约待触发",
  DISPATCHING: "等待接单",
  OFFERED: "等待司机应答",
  ACCEPTED: "司机已接单",
  ARRIVED: "司机已到达",
  IN_TRIP: "行程中",
  WAIT_PAYMENT: "待支付",
  COMPLETED: "已完成",
  CANCELLED: "已取消",
};

export const businessTime = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

// D01 在无可用估计时仍返回 ETA 对象，空时间和时长不能转换成 1970 年或 0 分钟。
export function etaDisplay(eta: EtaDTO | null) {
  if (
    !eta ||
    eta.method === "UNAVAILABLE" ||
    eta.estimated_arrival_at === null ||
    eta.duration_s === null
  )
    return null;
  return {
    arrival: businessTime.format(new Date(eta.estimated_arrival_at)),
    minutes: Math.ceil(eta.duration_s / 60),
    source:
      eta.method === "JOURNEY_TRAFFIC"
        ? "当前行驶速度与高德路况"
        : eta.method === "JOURNEY_SPEED"
          ? "按行驶速度估算 · 无完整实时路况"
          : eta.method === "AMAP"
            ? "高德道路预计时长"
            : eta.method === "HISTORICAL"
              ? "按历史均速估算"
              : "随机森林预测",
    updated: businessTime.format(new Date(eta.updated_at)),
  };
}

export function deliveryEstimate(
  status: Types["OrderStatus"],
  booked: EtaDTO | null,
  live?: EtaDTO | null,
) {
  if (["ACCEPTED", "ARRIVED", "IN_TRIP"].includes(status)) {
    const current = live?.segment_type === "SERVICE" ? etaDisplay(live) : null;
    if (!current) return null;
    const basis =
      status === "ACCEPTED"
        ? "含接驾和载客时间"
        : status === "ARRIVED"
          ? "按现在上车出发"
          : "剩余行程";
    return {
      ...current,
      basis,
      source: live?.method === "AMAP" ? "高德躲避拥堵路线估算" : current.source,
    };
  }
  const original = etaDisplay(booked);
  return original ? { ...original, basis: "下单时预计" } : null;
}

// datetime-local 没有时区。按项目业务时区解析，不使用浏览器所在时区。
export function reservationMessage(input: string, now = Date.now()) {
  if (!input) return "请选择出发时间";
  const delay = Date.parse(input + ":00+08:00") - now;
  if (!Number.isFinite(delay) || delay < 30 * 60_000 || delay > 7 * 86_400_000)
    return "请选择 30 分钟后至 7 天内的出发时间";
  return "";
}

export function pageNumber(value: unknown) {
  if (typeof value !== "string" || !/^[1-9]\d*$/.test(value)) return 1;
  const page = Number(value);
  return Number.isSafeInteger(page * 20) ? page : 1;
}

// B09：位置超过 15 秒未更新即标记为过期（标旧），缺省或非法时间按不可用处理。
export const POSITION_FRESH_MS = 15000;
export function positionFreshness(
  updatedAt: string | null | undefined,
  now = Date.now(),
) {
  if (!updatedAt) return null;
  const parsed = Date.parse(updatedAt);
  if (!Number.isFinite(parsed)) return null;
  const ageMs = Math.max(0, now - parsed);
  return { ageMs, stale: ageMs > POSITION_FRESH_MS };
}
