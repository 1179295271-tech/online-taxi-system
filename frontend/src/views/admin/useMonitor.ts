import { ref, shallowRef } from "vue";
import type { Types } from "../../api/http";
import {
  adminOrders,
  adminReport,
  type AdminOrderFilters,
  type AdminReportFilters,
} from "../../api/admin";

// 日期包含结束日：API 的右端点是次日北京时间零点（与乘客历史筛选同一口径）。
export function adminRange(start: string, end: string) {
  const midnight = (day: string) => Date.parse(day + "T00:00:00+08:00");
  return {
    from: start ? new Date(midnight(start)).toISOString() : undefined,
    to: end ? new Date(midnight(end) + 86400000).toISOString() : undefined,
  };
}

// 报表默认区间：最近 7 天（北京时间，含今天）。
export function defaultReportRange(now = Date.now()) {
  const shift = 8 * 3600_000;
  const day = (time: number) =>
    new Date(time + shift).toISOString().slice(0, 10);
  return { start: day(now - 6 * 86400_000), end: day(now) };
}

export function useAdminOrders() {
  const data = shallowRef<Types["Page_AdminOrderDTO_"]>();
  const loading = ref(false);
  const error = ref("");
  let generation = 0;
  async function load(filters: AdminOrderFilters = {}) {
    const current = ++generation;
    loading.value = true;
    error.value = "";
    try {
      const result = await adminOrders(filters);
      if (current === generation) data.value = result;
    } catch {
      if (current === generation)
        error.value = data.value
          ? "刷新失败，当前为上次获取的订单。"
          : "订单加载失败，请重试。";
    } finally {
      if (current === generation) loading.value = false;
    }
  }
  return { data, loading, error, load };
}

export function useAdminReport() {
  const data = shallowRef<Types["AdminReportDTO"]>();
  const loading = ref(false);
  const error = ref("");
  let generation = 0;
  async function load(filters: AdminReportFilters) {
    const current = ++generation;
    loading.value = true;
    error.value = "";
    try {
      const result = await adminReport(filters);
      if (current === generation) data.value = result;
    } catch {
      if (current === generation)
        error.value = data.value
          ? "刷新失败，当前为上次获取的报表。"
          : "报表加载失败，请重试。";
    } finally {
      if (current === generation) loading.value = false;
    }
  }
  return { data, loading, error, load };
}
