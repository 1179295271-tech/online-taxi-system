import { ref, shallowRef } from "vue";
import type { Types } from "../../api/http";
import { driverIncome } from "../../api/driver";

export type IncomeFilters = {
  from?: string;
  to?: string;
  page?: number;
  mode?: "REAL" | "SIMULATION" | "ALL";
};

// 日期包含结束日：API 的右端点是次日北京时间零点（与乘客历史筛选同一口径）。
export function incomeFilters(start: string, end: string) {
  const midnight = (day: string) => Date.parse(day + "T00:00:00+08:00");
  return {
    from: start ? new Date(midnight(start)).toISOString() : undefined,
    to: end ? new Date(midnight(end) + 86400000).toISOString() : undefined,
  };
}

// 司机收入只读结算事实；只采用最新一次请求的响应，失败保留上次快照。
export function useIncome() {
  const data = shallowRef<Types["DriverIncomeDTO"]>();
  const loading = ref(false);
  const error = ref("");
  let generation = 0;

  async function load(filters: IncomeFilters = {}) {
    const current = ++generation;
    loading.value = true;
    error.value = "";
    try {
      const result = await driverIncome(filters);
      if (current === generation) data.value = result;
    } catch {
      if (current === generation)
        error.value = data.value
          ? "刷新失败，当前为上次获取的收入。"
          : "收入加载失败，请重试。";
    } finally {
      if (current === generation) loading.value = false;
    }
  }
  return { data, loading, error, load };
}
