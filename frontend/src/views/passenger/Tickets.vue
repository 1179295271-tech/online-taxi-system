<script setup lang="ts">
import { computed, ref, watch, onScopeDispose } from "vue";
import { useRoute } from "vue-router";
import { useAuth } from "../../stores/auth";
import type { Types } from "../../api/http";
import { getOrder } from "../../api/order";
import { listTickets } from "../../api/passengerServices";
import { isOrderId } from "./orderCommand";
import { statuses } from "./ticketForm";
import { orderLabels } from "./trip";
import { useQuery } from "./useQuery";
import TicketForm from "./TicketForm.vue";
import TicketItem from "./TicketItem.vue";

const route = useRoute();
const auth = useAuth();
const orderId = computed(() =>
  isOrderId(route.query.order_id) ? route.query.order_id : undefined,
);
const bad = computed(
  () => route.query.order_id !== undefined && !orderId.value,
);
const page = ref(1);
const filter = ref<Types["TicketStatus"] | "">("");
const notice = ref("");
const formId = ref(0);
const order = useQuery(() => getOrder(orderId.value!));
const { load, reset, loading, failed, data } = useQuery(() =>
  listTickets(page.value, orderId.value, filter.value || undefined),
);
function show(target = 1) {
  if (!auth.user || bad.value) return;
  page.value = target;
  void load();
}
function done(message: string, created = false) {
  if (created) formId.value++;
  notice.value = message;
  filter.value = "";
  show();
}
watch(
  [() => route.query.order_id, () => auth.user?.id],
  () => {
    formId.value++;
    reset();
    order.reset();
    filter.value = "";
    notice.value = "";
    if (!auth.user || bad.value) return;
    if (orderId.value) void order.load();
    show();
  },
  { immediate: true, flush: "sync" },
);
onScopeDispose(() => {
  reset();
  order.reset();
});
</script>
<template>
  <h1>投诉与工单</h1>
  <p v-if="bad" role="alert">无效的订单编号。</p>
  <div v-else :class="orderId ? 'columns' : ''">
    <section v-if="orderId" class="panel">
      <h2>提交工单</h2>
      <p v-if="order.loading.value">正在核对订单…</p>
      <p v-else-if="order.failed.value" role="alert">
        无法访问该订单。<button class="link" @click="order.load">重试</button>
      </p>
      <template v-else-if="order.data.value?.id === orderId">
        <p>
          {{ orderLabels[order.data.value.status] }} ·
          {{ order.data.value.order_no }}
        </p>
        <TicketForm
          :key="formId"
          :order-id="orderId"
          :in-trip="order.data.value.status === 'IN_TRIP'"
          :completed="
            order.data.value.status === 'COMPLETED' && !!order.data.value.driver
          "
          :paid="
            order.data.value.status === 'COMPLETED' &&
            !!order.data.value.paid_at
          "
          :initial-kind="
            route.query.kind === 'LOST_ITEM' &&
            order.data.value.status === 'COMPLETED' &&
            order.data.value.driver
              ? 'LOST_ITEM'
              : route.query.kind === 'REFUND' &&
                  order.data.value.status === 'COMPLETED'
                ? 'REFUND'
                : 'COMPLAINT'
          "
          @done="done($event, true)"
          @refresh="show()"
        />
      </template>
    </section>
    <section class="panel">
      <h2>{{ orderId ? "本单工单" : "我的工单" }}</h2>
      <p v-if="!orderId">打开历史行程中的订单，选择“投诉与工单”即可提交。</p>
      <div class="tools">
        <select aria-label="工单状态" v-model="filter" @change="show()">
          <option value="">全部状态</option>
          <option
            v-for="(label, value) in statuses"
            :key="value"
            :value="value"
          >
            {{ label }}
          </option>
        </select>
        <button class="link" :disabled="loading" @click="show()">
          刷新工单
        </button>
      </div>
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="loading">正在查询工单…</p>
      <p v-else-if="failed" role="alert">工单加载失败，请重新刷新。</p>
      <template v-else-if="data">
        <p v-if="!data.total">暂无符合条件的工单。</p>
        <small v-else
          >共 {{ data.total }} 条 · 点击查看处理记录和补充材料</small
        >
        <TicketItem
          v-for="ticket in data.items"
          :key="ticket.id"
          :ticket="ticket"
          @done="done"
        />
        <div class="tools" v-if="data.total > data.page_size">
          <button class="link" :disabled="page <= 1" @click="show(page - 1)">
            上一页
          </button>
          第 {{ page }} 页
          <button
            class="link"
            :disabled="page * data.page_size >= data.total"
            @click="show(page + 1)"
          >
            下一页
          </button>
        </div>
      </template>
    </section>
  </div>
  <div class="tools">
    <RouterLink v-if="orderId" class="link" :to="'/passenger/orders/' + orderId"
      >返回订单</RouterLink
    >
    <RouterLink v-if="orderId" class="link" to="/passenger/tickets"
      >我的全部工单</RouterLink
    >
    <RouterLink class="link" to="/passenger/history">返回历史行程</RouterLink>
  </div>
</template>
<style scoped>
.panel {
  min-width: 0;
  overflow-wrap: anywhere;
}
.tools {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px 18px;
  margin: 16px 0;
}
select {
  padding: 8px 10px;
  border: 1px solid #b4cac2;
  border-radius: 9px;
  background: white;
}
small {
  color: #536a64;
}
[role="alert"] {
  color: #9e3921;
}
[role="status"] {
  color: #106451;
  font-weight: 600;
}
</style>
