<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { listOrders } from "../../api/order";
import { useAuth } from "../../stores/auth";
import { orderLabels } from "./trip";
import { historyFilters, historyQuery, historySearch } from "./historyFilters";
import ExportTrips from "./ExportTrips.vue";
import { useQuery } from "./useQuery";

const route = useRoute();
const router = useRouter();
const auth = useAuth();
const applied = computed(() => historySearch(route.query));
function query(page = 1) {
  return {
    ...historyQuery(applied.value, page),
    mode: route.query.mode === "SIMULATION" ? "SIMULATION" : undefined,
  };
}
const form = ref({ ...applied.value });
const invalid = computed(
  () => !!form.value.end && form.value.start > form.value.end,
);
const {
  data: page,
  loading,
  failed,
  load,
  reset,
} = useQuery(() =>
  listOrders({
    ...historyFilters(route.query),
    mode: route.query.mode === "SIMULATION" ? "SIMULATION" : "REAL",
  }),
);

watch(
  () => route.query,
  () => {
    form.value = { ...applied.value };
    if (invalid.value) reset();
    else void load();
  },
  { immediate: true },
);

async function apply(clear = false) {
  if (clear) form.value = historySearch({});
  if (invalid.value) return;
  const target = {
    query: {
      ...historyQuery(form.value),
      mode: route.query.mode === "SIMULATION" ? "SIMULATION" : undefined,
    },
  };
  if (router.resolve(target).fullPath === route.fullPath) await load();
  else await router.push(target);
}
</script>
<template>
  <h1>历史行程</h1>
  <p>
    {{ route.query.mode === "SIMULATION" ? "模拟场景历史" : "实际用车历史" }} ·
    <RouterLink
      :to="
        route.query.mode === 'SIMULATION'
          ? '/passenger/history'
          : '/passenger/history?mode=SIMULATION'
      "
      >{{
        route.query.mode === "SIMULATION" ? "查看实际行程" : "单独查看模拟行程"
      }}</RouterLink
    >
  </p>
  <section class="panel">
    <div class="paging">
      <h2>本人订单</h2>
      <RouterLink class="link" to="/passenger/tickets">我的工单</RouterLink>
    </div>
    <form @submit.prevent="apply()">
      <label
        >订单状态
        <select v-model="form.status">
          <option value="">全部状态</option>
          <option
            v-for="(label, status) in orderLabels"
            :key="status"
            :value="status"
          >
            {{ label }}
          </option>
        </select>
      </label>
      <label
        >用车类型
        <select v-model="form.type">
          <option value="">全部类型</option>
          <option value="IMMEDIATE">即时</option>
          <option value="RESERVATION">预约</option>
        </select>
      </label>
      <label
        >开始日期<input
          v-model="form.start"
          type="date"
          min="0001-01-02"
          max="9999-12-31"
      /></label>
      <label
        >结束日期<input
          v-model="form.end"
          type="date"
          min="0001-01-02"
          max="9999-12-31"
      /></label>
      <div class="actions">
        <button class="primary" :disabled="invalid">筛选</button>
        <button class="link" type="button" @click="apply(true)">重置</button>
      </div>
    </form>
    <p v-if="invalid" role="alert">开始日期不能晚于结束日期。</p>
    <small v-else>按北京时间的下单日期筛选，包含结束当天。</small>
    <ExportTrips
      v-if="page && !loading"
      :filters="{
        ...historyFilters(route.query),
        mode: route.query.mode === 'SIMULATION' ? 'SIMULATION' : 'REAL',
      }"
      :total="page.total"
      :dirty="
        invalid ||
        form.start !== applied.start ||
        form.end !== applied.end ||
        form.type !== applied.type ||
        form.status !== applied.status
      "
    />
    <p v-if="loading" role="status">正在加载行程…</p>
    <p v-else-if="failed" role="alert">
      行程加载失败。 <button class="link" @click="load">重新加载</button>
    </p>
    <template v-else-if="page">
      <p v-if="!page.items.length">
        {{
          page.page > 1
            ? "本页暂无记录"
            : applied.status || applied.start || applied.end || applied.type
              ? "没有符合条件的行程"
              : "暂无行程记录"
        }}
      </p>
      <RouterLink
        v-for="order in page.items"
        :key="order.id"
        class="ride"
        :to="{
          path: '/passenger/orders/' + encodeURIComponent(order.id),
          query: query(page.page),
        }"
      >
        <span class="status">{{ orderLabels[order.status] }}</span>
        <span
          >{{
            order.actual_fare === null ? "查看详情" : "¥" + order.actual_fare
          }}
          ›</span
        >
        <small class="number">{{ order.order_no }}</small>
      </RouterLink>
      <div class="paging">
        <RouterLink
          v-if="page.page > 1"
          class="link"
          :to="{ query: query(page.page - 1) }"
          >上一页</RouterLink
        >
        <small>第 {{ page.page }} 页 · 共 {{ page.total }} 条</small>
        <RouterLink
          v-if="page.page * page.page_size < page.total"
          class="link"
          :to="{ query: query(page.page + 1) }"
          >下一页</RouterLink
        >
      </div>
    </template>
    <RouterLink class="link" to="/passenger">返回乘客首页</RouterLink>
  </section>
  <p v-if="auth.demo">
    <RouterLink class="link" to="/passenger/orders/example"
      >查看订单详情示例</RouterLink
    >
    · 固定详情示例不计入订单；模拟场景订单在独立历史中查看
  </p>
</template>
<style scoped>
form {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr)) auto;
  gap: 14px;
  align-items: end;
  margin: 16px 0 8px;
}
label,
small {
  display: block;
  font-size: 13px;
  color: #536a64;
}
input,
select {
  display: block;
  width: 100%;
  min-width: 0;
  margin-top: 4px;
  border: 1px solid #d2dbd7;
  border-radius: 10px;
  padding: 0 10px;
  height: 44px;
  background: white;
  color: #1d4b40;
  font-size: 15px;
}
.actions,
.ride,
.paging {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}
.actions .primary {
  height: 44px;
  width: auto;
  padding: 0 28px;
  margin: 0;
}
.ride,
.paging {
  margin: 14px 0;
  flex-wrap: wrap;
}
.ride {
  border-bottom: 1px solid #e1e9e7;
  padding: 8px 0 16px;
  color: #106451;
  text-decoration: none;
  overflow-wrap: anywhere;
}
.status {
  font-weight: 600;
}
.number {
  order: 1;
  flex: 1;
}
.ride span:last-of-type {
  order: 2;
}
@media (max-width: 540px) {
  .ride {
    row-gap: 3px;
  }
  .number {
    order: 3;
    flex-basis: 100%;
  }
}
.panel [role="alert"] {
  color: #aa3928;
}
@media (max-width: 760px) {
  form {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  label:first-child,
  .actions {
    grid-column: 1/-1;
  }
  .actions .primary {
    flex: 1;
  }
}
@media (max-width: 410px) {
  form {
    grid-template-columns: minmax(0, 1fr);
    gap: 8px;
  }
}
</style>
