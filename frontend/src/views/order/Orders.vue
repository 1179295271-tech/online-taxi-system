<script setup lang="ts">
import { ref, onMounted } from "vue";
import type { Types } from "../../api/http";
import { orders } from "../../api/order";
const page = ref<Types["Page_OrderSummary_"]>();
const labels: Record<Types["OrderStatus"], string> = {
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
async function load(n: number) {
  try {
    page.value = await orders(n);
  } catch {
    /* shown by interceptor */
  }
}
onMounted(() => load(1));
</script>
<template>
  <h1>我的订单</h1>
  <section class="panel" v-if="page">
    <p v-if="!page.total">暂无行程记录</p>
    <p v-for="o in page.items" :key="o.id">
      {{ o.order_no }} · {{ labels[o.status] }}　{{
        o.actual_fare === null ? "" : "¥" + o.actual_fare
      }}
    </p>
    <button v-if="page.page > 1" class="link" @click="load(page.page - 1)">
      上一页
    </button>
    <button
      v-if="page.page * page.page_size < page.total"
      class="link"
      @click="load(page.page + 1)"
    >
      下一页
    </button>
  </section>
</template>
