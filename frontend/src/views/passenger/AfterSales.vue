<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { listOrders, getOrder } from "../../api/order";
import { useQuery } from "./useQuery";
import type { Types } from "../../api/http";
import { orderLabels } from "./trip";
const route = useRoute();
const kind = computed(() =>
  route.query.kind === "REFUND" ? "REFUND" : "COMPLAINT",
);
const page = ref(1);
const query = useQuery(async () => {
  const list = await listOrders({
    page: page.value,
    mode: "ALL",
    status: kind.value === "REFUND" ? "COMPLETED" : undefined,
  });
  const details = await Promise.all(list.items.map((o) => getOrder(o.id)));
  return { ...list, details };
});
const { data, loading, failed, load } = query;
watch(
  kind,
  () => {
    page.value = 1;
    void load();
  },
  { immediate: true },
);
async function turn(delta: number) {
  page.value += delta;
  await load();
}
function target(o: Types["OrderDTO"]) {
  return {
    path: "/passenger/tickets",
    query: { order_id: o.id, kind: kind.value },
  };
}
</script>
<template>
  <div class="after-sales">
    <RouterLink class="back-link" to="/passenger/me">‹ 返回我的</RouterLink>
    <h1>{{ kind === "REFUND" ? "申请退款" : "投诉与反馈" }}</h1>
    <p class="after-subtitle">
      {{
        kind === "REFUND"
          ? "选择已支付行程，提交退款诉求。平台审核通过后执行退款。"
          : "选择相关行程，我们会记录你的反馈并跟进处理。"
      }}
    </p>
    <div class="after-tabs">
      <RouterLink
        to="/passenger/after-sales?kind=COMPLAINT"
        :class="{ chosen: kind === 'COMPLAINT' }"
        >投诉与反馈</RouterLink
      ><RouterLink
        to="/passenger/after-sales?kind=REFUND"
        :class="{ chosen: kind === 'REFUND' }"
        >申请退款</RouterLink
      ><RouterLink to="/passenger/tickets">处理进度 ›</RouterLink>
    </div>
    <p v-if="loading" role="status">正在加载本人行程…</p>
    <p v-else-if="failed" role="alert">
      加载失败。<button @click="load">重新加载</button>
    </p>
    <template v-else-if="data"
      ><section class="after-empty" v-if="!data.details.length">
        <h2>
          {{
            kind === "REFUND" ? "暂无可申请退款的已支付行程" : "暂无行程记录"
          }}
        </h2>
        <p>
          {{
            kind === "REFUND"
              ? "退款申请须关联已支付完成的订单。"
              : "完成叫车后，可在此选择对应订单反馈。"
          }}
        </p>
        <RouterLink to="/passenger">去叫车 ›</RouterLink>
      </section>
      <article v-for="o in data.details" :key="o.id" class="after-order">
        <div>
          <span
            >{{ orderLabels[o.status]
            }}{{ o.scenario_id ? " · 示例行程" : "" }}</span
          ><small>{{
            new Date(o.created_at).toLocaleString("zh-CN", {
              timeZone: "Asia/Shanghai",
            })
          }}</small>
        </div>
        <h3>{{ o.origin.name }} <span>→</span> {{ o.destination.name }}</h3>
        <footer>
          <b>¥{{ o.actual_fare ?? o.estimated_fare }}</b
          ><RouterLink :to="target(o)">{{
            kind === "REFUND" ? "申请退款" : "反馈此行程"
          }}</RouterLink>
        </footer>
      </article>
      <div class="after-paging">
        <button :disabled="page <= 1" @click="turn(-1)">上一页</button
        ><span>第 {{ page }} 页 · 共 {{ data.total }} 条</span
        ><button
          :disabled="page * data.page_size >= data.total"
          @click="turn(1)"
        >
          下一页
        </button>
      </div></template
    >
  </div>
</template>
<style scoped>
.after-sales {
  max-width: 800px;
  margin: auto;
}
.after-sales h1 {
  font-size: 26px;
  margin: 20px 0 8px;
}
.back-link {
  color: #8d969e;
  font-size: 12px;
  box-shadow: none;
  text-decoration: none;
}
.after-subtitle {
  font-size: 12px;
  color: #9da5ad;
}
.after-tabs {
  display: flex;
  gap: 10px;
  align-items: center;
  margin: 24px 0;
  flex-wrap: wrap;
}
.after-tabs a {
  color: #8a949c;
  background: #fff;
  border-radius: 20px;
  padding: 9px 15px;
  font-size: 12px;
  text-decoration: none;
  box-shadow: none;
}
.after-tabs .chosen {
  background: #fff0e5;
  color: #d88249;
}
.after-tabs a:last-child {
  margin-left: auto;
  background: transparent;
  padding: 6px;
}
.after-empty {
  padding: 55px 20px;
  text-align: center;
  background: #fff;
  border-radius: 18px;
}
.after-empty h2 {
  font-size: 17px;
}
.after-empty p {
  color: #a2abb3;
  font-size: 12px;
}
.after-empty a {
  color: #ed8b4b;
  text-decoration: none;
}
.after-order {
  border-radius: 15px;
  background: #fff;
  margin: 14px 0;
  padding: 20px;
}
.after-order > div {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  color: #52a68b;
  font-size: 12px;
}
.after-order small {
  color: #a5adb4;
  font-size: 10px;
}
.after-order h3 {
  font-size: 15px;
  font-weight: 500;
  margin: 18px 0;
}
.after-order h3 span {
  color: #c0c7cd;
  padding: 0 5px;
}
.after-order footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-top: 1px solid #f3f4f6;
  padding-top: 14px;
}
.after-order b {
  font-size: 19px;
}
.after-order a {
  text-decoration: none;
  box-shadow: none;
  font-size: 12px;
  padding: 7px 13px;
  border-radius: 8px;
  color: #df8a52;
  border: 1px solid #f0d7c7;
}
.after-paging {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  color: #98a2aa;
  padding: 20px 0;
}
</style>
