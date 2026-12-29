import type { Types } from "../../api/http";

export const orderLabels: Record<Types["OrderStatus"], string> = {
  SCHEDULED: "预约待触发",
  DISPATCHING: "待派单",
  OFFERED: "待接单",
  ACCEPTED: "已接单",
  ARRIVED: "已到达",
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
