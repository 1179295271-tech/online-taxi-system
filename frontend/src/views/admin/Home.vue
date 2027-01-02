<script setup lang="ts">
import { ref, onMounted } from "vue";
import type { Types } from "../../api/http";
import CouponGrant from "./CouponGrant.vue";
import { overview } from "../../api/admin";
const stats = ref<Types["Overview"]>();
const metrics = {
  passengers: "乘客人数",
  drivers: "司机人数",
  online: "已出车司机",
  orders: "订单总数",
};
onMounted(async () => {
  try {
    stats.value = await overview();
  } catch {
    /* shown by interceptor */
  }
});
</script>
<template>
  <h1>运营概览</h1>
  <div class="columns" v-if="stats">
    <section v-for="(label, k) in metrics" :key="k" class="panel">
      <p>{{ label }}</p>
      <strong>{{ stats[k] }}</strong>
    </section>
  </div>
  <section class="panel">
    <h2>后台管理</h2>
    <p>
      <RouterLink class="link" to="/admin/orders">订单监控</RouterLink>
      　<RouterLink class="link" to="/admin/reports">运营报表</RouterLink>
      　<RouterLink class="link" to="/admin/refunds">退款处理</RouterLink>
      　<RouterLink class="link" to="/admin/algorithm-runs"
        >算法实验</RouterLink
      >
    </p>
  </section>
  <CouponGrant />
</template>
