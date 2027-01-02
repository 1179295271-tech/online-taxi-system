<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import type { Types } from "../../api/http";
import { businessTime } from "../passenger/trip";
import { useRefundDesk, type RefundForm } from "./useRefundDesk";

const desk = useRefundDesk();
const { tickets, ticket, order, refund, busy, error, notice } = desk;
const form = ref<RefundForm>({
  ticket_id: "",
  payment_id: "",
  amount: "",
  reason: "",
});
const refundId = ref("");
const ticketLabels: Record<Types["TicketType"], string> = {
  REFUND: "退款申请",
  COMPLAINT: "投诉",
  LOST_ITEM: "遗失物品找回",
  NO_SHOW: "爽约",
  APPEAL: "申诉",
  TERMINATE: "异常终止",
};
const refundLabels: Record<Types["RefundDTO"]["status"], string> = {
  PENDING: "处理中",
  UNKNOWN: "待核实",
  CONFIRMED: "已确认退款",
  FAILED: "失败",
};
const time = (value: string) => businessTime.format(new Date(value));

watch(ticket, (value) => {
  if (value) form.value.ticket_id = value.id;
});
watch(order, (value) => {
  if (!value) return;
  form.value.payment_id = value.payment_id ?? "";
  form.value.amount = value.actual_fare ?? "";
});
onMounted(() => desk.loadTickets());
</script>
<template>
  <h1>退款处理</h1>
  <section class="panel">
    <h2>已结单工单（退款依据）</h2>
    <small
      >选择一张已结单（RESOLVED）的工单作为退款依据；能否退款由服务端复核（须工单获支持、支付成功且未超额）。</small
    >
    <p v-if="!tickets.length">暂无已结单工单。</p>
    <ul v-else class="tickets">
      <li v-for="item of tickets" :key="item.id">
        <button
          class="link"
          :disabled="busy"
          @click="desk.selectTicket(item.id)"
        >
          #{{ item.id }} · {{ ticketLabels[item.ticket_type] }} · 订单
          {{ item.order_id }} · {{ item.result }}
        </button>
      </li>
    </ul>
  </section>
  <section class="panel" v-if="ticket">
    <h2>所选工单与订单</h2>
    <p>
      工单 #{{ ticket.id }} · {{ ticketLabels[ticket.ticket_type] }} · 订单
      {{ ticket.order_id }} · 处置结果：{{ ticket.result }}
    </p>
    <p v-if="order">
      订单 {{ order.order_no }} · {{ order.display_status }} · 实际费用
      {{ order.actual_fare !== null ? "¥" + order.actual_fare : "—" }} · 支付
      {{ order.payment_status ?? "无" }}（编号 {{ order.payment_id ?? "—" }}）
    </p>
    <p v-else>未找到该订单的支付信息，请手动填写支付编号与金额。</p>
  </section>
  <section class="panel">
    <h2>发起退款</h2>
    <form class="refund-form" @submit.prevent="desk.submit(form)">
      <label
        >工单编号<input
          v-model="form.ticket_id"
          inputmode="numeric"
          placeholder="如 123"
      /></label>
      <label
        >支付编号<input
          v-model="form.payment_id"
          inputmode="numeric"
          placeholder="选择工单后自动填入"
      /></label>
      <label
        >退款金额（元）<input
          v-model="form.amount"
          inputmode="decimal"
          placeholder="如 3.00"
      /></label>
      <label
        >退款原因<input
          v-model="form.reason"
          maxlength="200"
          placeholder="核实工单后退款"
      /></label>
      <button class="primary" :disabled="busy">
        {{ busy ? "处理中…" : "提交退款" }}
      </button>
    </form>
    <p v-if="error" class="warning" role="alert">{{ error }}</p>
    <p v-if="notice" role="status" class="notice">{{ notice }}</p>
  </section>
  <section class="panel">
    <h2>退款状态</h2>
    <template v-if="refund">
      <dl>
        <dt>退款编号</dt>
        <dd>{{ refund.id }}</dd>
        <dt>状态</dt>
        <dd>{{ refundLabels[refund.status] }}（{{ refund.status }}）</dd>
        <dt>金额</dt>
        <dd>¥{{ refund.amount }}</dd>
        <dt>原支付 / 订单 / 工单</dt>
        <dd>
          {{ refund.payment_id }} / {{ refund.order_id }} /
          {{ refund.ticket_id ?? "—" }}
        </dd>
        <template v-if="refund.provider_ref">
          <dt>渠道参考</dt>
          <dd>{{ refund.provider_ref }}</dd>
        </template>
        <dt>创建 / 更新</dt>
        <dd>{{ time(refund.created_at) }} / {{ time(refund.updated_at) }}</dd>
        <template v-if="refund.confirmed_at">
          <dt>确认时刻</dt>
          <dd>{{ time(refund.confirmed_at) }}</dd>
        </template>
        <template v-if="refund.last_error">
          <dt>最后错误</dt>
          <dd>{{ refund.last_error }}</dd>
        </template>
      </dl>
      <button class="link" :disabled="busy" @click="desk.refreshRefund()">
        刷新核实
      </button>
    </template>
    <p v-else>提交退款或按退款编号查询后在此显示状态。</p>
    <div class="lookup">
      <label
        >退款编号<input
          v-model="refundId"
          inputmode="numeric"
          placeholder="已有退款编号"
      /></label>
      <button
        class="link"
        :disabled="busy || !refundId.trim()"
        @click="desk.refreshRefund(refundId)"
      >
        查询核实
      </button>
    </div>
    <small
      >未知/处理中不代表失败也不代表成功：以「刷新核实」的服务端结果为准，不要换内容重复发起。失败后如需再次退款，应依据新的有效工单。</small
    >
  </section>
  <RouterLink class="link back" to="/admin">返回后台首页</RouterLink>
</template>
<style scoped>
.panel {
  min-width: 0;
  overflow-wrap: anywhere;
}
small {
  display: block;
  color: #59706a;
  font-size: 13px;
  font-weight: 400;
  margin-top: 6px;
}
.tickets {
  list-style: none;
  padding: 0;
  margin: 8px 0 0;
}
.tickets li {
  margin: 6px 0;
}
.tickets .link {
  text-align: left;
}
.refund-form {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 12px;
}
.refund-form label {
  display: grid;
  gap: 4px;
  color: #59706a;
  font-size: 13px;
}
.refund-form .primary {
  margin: 0;
}
dl {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 8px 16px;
}
dt {
  color: #59706a;
}
dd {
  margin: 0;
  text-align: right;
  font-weight: 600;
}
.lookup {
  display: flex;
  align-items: end;
  gap: 10px;
  margin-top: 12px;
}
.lookup label {
  display: grid;
  gap: 4px;
  color: #59706a;
  font-size: 13px;
}
.warning {
  color: #a43b20;
}
.notice {
  color: #106451;
}
</style>
