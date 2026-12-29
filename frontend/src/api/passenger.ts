import { get, type Types } from "./http";
import { orders } from "./order";

export const contacts = () => get<Types["Contact"][]>("/me/contacts");

// D03 提供详情前，只使用本人订单分页。查不到时不补造详情，也不尝试遍历其他页。
export async function passengerSummary(id: string, page: number) {
  if (!/^\d+$/.test(id)) return;
  const result = await orders(page);
  return result.items.find((order) => order.id === id);
}
