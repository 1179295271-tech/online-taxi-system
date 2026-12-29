<script setup lang="ts">
import { computed, watch } from "vue";
import { useRoute } from "vue-router";
import { orders } from "../../api/order";
import { useAuth } from "../../stores/auth";
import { orderLabels, pageNumber } from "./trip";
import { useQuery } from "./useQuery";

const route = useRoute();
const auth = useAuth();
const current = computed(() => pageNumber(route.query.page));
const {
  data: page,
  loading,
  failed,
  load,
} = useQuery(() => orders(current.value));
watch(current, load, { immediate: true });
</script>
<template>
  <h1>历史行程</h1>
  <section class="panel">
    <h2>本人订单</h2>
    <p v-if="loading" role="status">正在加载行程…</p>
    <p v-else-if="failed" role="alert">
      行程加载失败。 <button class="link" @click="load">重新加载</button>
    </p>
    <template v-else-if="page">
      <p v-if="!page.items.length">
        {{ page.page === 1 ? "暂无行程记录" : "本页暂无记录" }}
      </p>
      <RouterLink
        v-for="order in page.items"
        :key="order.id"
        class="ride"
        :to="{
          path: '/passenger/orders/' + encodeURIComponent(order.id),
          query: { page: page.page },
        }"
      >
        <span
          >{{ order.order_no
          }}<small>{{ orderLabels[order.status] }}</small></span
        >
        <span
          >{{
            order.actual_fare === null ? "查看详情" : "¥" + order.actual_fare
          }}
          ›</span
        >
      </RouterLink>
      <div class="paging">
        <RouterLink
          v-if="page.page > 1"
          class="link"
          :to="{ query: { page: page.page - 1 } }"
          >上一页</RouterLink
        >
        <RouterLink
          v-if="page.page * page.page_size < page.total"
          class="link"
          :to="{ query: { page: page.page + 1 } }"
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
    · 模拟行程不计入本人订单
  </p>
</template>
<style scoped>
.ride,
.paging {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 15px;
  margin: 12px 0;
}
.ride {
  border-bottom: 1px solid #e1e9e7;
  padding: 8px 0 16px;
  color: #106451;
  text-decoration: none;
  overflow-wrap: anywhere;
}
.ride span:last-child {
  flex-shrink: 0;
}
small {
  display: block;
  color: #536a64;
}
</style>
