import type { Types } from "../../api/http";

export const items = [
  ["base", "起步费"],
  ["distance", "里程费"],
  ["duration", "时长费"],
  ["discount", "优惠抵扣"],
  ["rounding_adjustment", "舍入调整"],
] as const;

export function differenceText(value: string | null) {
  if (value === null) return "差额待核实";
  if (value === "0.00" || value === "-0.00") return "与预估相同";
  return value.startsWith("-")
    ? "比预估少 ¥" + value.slice(1)
    : "比预估多 ¥" + value;
}

// 分项只用于解释差额，按整数分比较两份快照。总额与差额始终用服务端原值。
export function changedItems(
  estimate: Types["FareDTO"],
  actual: Types["FareDTO"] | null,
) {
  if (!actual) return "";
  const cents = (price: string) => BigInt(price.replace(".", ""));
  const changes: string[] = [];
  for (const [key, label] of items) {
    const change = cents(actual[key]) - cents(estimate[key]);
    if (change === 0n) continue;
    const amount = change > 0n ? change : -change;
    const fraction = String(amount % 100n).padStart(2, "0");
    changes.push(
      `${label}${change > 0n ? "增加" : "减少"} ¥${amount / 100n}.${fraction}`,
    );
  }
  return changes.join("，");
}

export function tripTime(seconds: number | null) {
  if (seconds === null) return "—";
  const total = Math.round(seconds);
  const minutes = Math.floor(total / 60);
  return (
    (minutes ? minutes + " 分" : "") +
    (total % 60 || !minutes ? (total % 60) + " 秒" : "")
  );
}
