<script setup lang="ts">
import { computed, watch, ref } from "vue";
import type { Types } from "../../api/http";
import { businessTime } from "../passenger/trip";
import { incomeFilters, useIncome } from "./useIncome";
import { useRoute } from "vue-router";
const route = useRoute();

const { data, loading, error, load } = useIncome();
const start = ref("");
const end = ref("");
const page = ref(1);
const invalid = computed(
  () => !!start.value && !!end.value && start.value > end.value,
);
const typeLabels: Record<Types["IncomeEntryType"], string> = {
  INCOME: "行程收入",
  REFUND: "退款冲正",
};
const time = (value: string) => businessTime.format(new Date(value));

async function search(reset = true) {
  if (invalid.value) return;
  if (reset) page.value = 1;
  await load({
    ...incomeFilters(start.value, end.value),
    page: page.value,
    mode: route.query.mode === "SIMULATION" ? "SIMULATION" : "REAL",
  });
}
async function go(target: number) {
  page.value = target;
  await search(false);
}
watch(
  () => route.query.mode,
  () => void search(),
  { immediate: true },
);
</script>
<template>
  <h1>我的收入</h1>
  <p>
    {{
      route.query.mode === "SIMULATION"
        ? "模拟场景收入（测试流水）"
        : "实际业务结算"
    }}
    ·
    <RouterLink
      :to="
        route.query.mode === 'SIMULATION'
          ? '/driver/income'
          : '/driver/income?mode=SIMULATION'
      "
      >{{
        route.query.mode === "SIMULATION" ? "查看实际业务" : "单独查看模拟收入"
      }}</RouterLink
    >
  </p>
  <form class="panel filters" @submit.prevent="search()">
    <label>开始日期<input v-model="start" type="date" /></label>
    <label>结束日期<input v-model="end" type="date" /></label>
    <button :disabled="loading || invalid">查询</button>
  </form>
  <p v-if="invalid" class="warning" role="alert">开始日期不能晚于结束日期。</p>
  <small v-else
    >按北京时间的入账日期筛选，包含结束当天；未填日期时统计全部历史。</small
  >
  <p v-if="error" class="warning" role="alert">
    {{ error }}
    <button class="link" :disabled="loading" @click="search(false)">
      重新加载
    </button>
  </p>
  <p v-if="loading && !data" role="status">正在加载收入…</p>
  <template v-if="data">
    <div class="columns">
      <section class="panel">
        <p>期间收入</p>
        <strong>¥{{ data.summary.total_income }}</strong>
      </section>
      <section class="panel">
        <p>退款冲正</p>
        <strong>¥{{ data.summary.total_refund }}</strong>
      </section>
      <section class="panel">
        <p>净收入</p>
        <strong>¥{{ data.summary.net_income }}</strong>
      </section>
      <section class="panel">
        <p>流水条数</p>
        <strong>{{ data.summary.entry_count }}</strong>
      </section>
    </div>
    <section class="panel">
      <h2>结算流水</h2>
      <p v-if="!data.entries.items.length">该区间暂无结算流水。</p>
      <ul v-else>
        <li v-for="entry of data.entries.items" :key="entry.id" class="row">
          <span>{{ entry.order_no }} · {{ typeLabels[entry.entry_type] }}</span>
          <span
            >¥{{ entry.amount
            }}<small>{{ time(entry.occurred_at) }}</small></span
          >
        </li>
      </ul>
      <div class="row" v-if="data.entries.total > data.entries.page_size">
        <button
          class="link"
          :disabled="loading || data.entries.page <= 1"
          @click="go(data.entries.page - 1)"
        >
          上一页
        </button>
        <small
          >第 {{ data.entries.page }} 页 · 共 {{ data.entries.total }} 条</small
        >
        <button
          class="link"
          :disabled="
            loading ||
            data.entries.page * data.entries.page_size >= data.entries.total
          "
          @click="go(data.entries.page + 1)"
        >
          下一页
        </button>
      </div>
      <small
        >收入来自支付成功后的结算流水；退款冲正为负数，净收入 = 收入 −
        冲正。</small
      >
    </section>
  </template>
  <RouterLink class="link back" to="/driver">返回司机工作台</RouterLink>
</template>
<style scoped>
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 12px;
}
.filters label {
  display: grid;
  gap: 4px;
  color: #59706a;
  font-size: 13px;
}
.columns {
  clear: both;
}
.panel {
  min-width: 0;
  overflow-wrap: anywhere;
}
.row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
small {
  display: block;
  color: #59706a;
  font-size: 13px;
  font-weight: 400;
}
.warning {
  color: #a43b20;
}
</style>
