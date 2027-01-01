<script setup lang="ts">
import { computed } from "vue";
import { CircleCheckFilled } from "@element-plus/icons-vue";
import type { Types } from "../../api/http";
import { changedItems, differenceText, items, tripTime } from "./bill";
import { businessTime } from "./trip";
import ReviewForm from "./ReviewForm.vue";
import type { useReview } from "./useReview";
import type { usePayment } from "./usePayment";
import { useAuth } from "../../stores/auth";
const auth = useAuth();

const props = defineProps<{
  order: Types["OrderDTO"];
  payment: ReturnType<typeof usePayment>;
  review: ReturnType<typeof useReview>;
  disabled: boolean;
}>();
const complete = computed(() => props.order.status === "COMPLETED");
const zero = computed(() => props.order.actual_fare === "0.00");
const changes = computed(() =>
  changedItems(props.order.estimated_fare_detail, props.order.fare_detail),
);
const button = computed(() => {
  const { action, busy, status } = props.payment;
  if (busy)
    return action === "query" || action === "refresh"
      ? "正在查询…"
      : "正在提交…";
  if (action === "query") return "查询支付结果";
  if (action === "refresh") return "刷新订单状态";
  if (action === "retry") return "重试原支付请求";
  if (zero.value) return "确认零元账单";
  return (
    (status === "FAILED" ? "重新支付" : "确认支付") +
    " ¥" +
    props.order.actual_fare
  );
});
</script>

<template>
  <section class="bill" aria-label="行程账单">
    <p v-if="auth.demo" role="status">
      当前使用测试支付渠道，支付及退款用于验证业务流程，不发生真实扣款。
    </p>
    <div class="amount">
      <span>实际费用</span>
      <b>{{
        order.actual_fare === null ? "待核实" : "¥" + order.actual_fare
      }}</b>
    </div>
    <div class="compare">
      <span>预估费用 ¥{{ order.estimated_fare }}</span>
      <span>{{ differenceText(order.fare_difference) }}</span>
    </div>
    <div v-if="changes" class="changes">{{ changes }}</div>
    <details v-if="order.fare_detail">
      <summary>查看费用明细</summary>
      <table aria-label="预估和实际费用对比">
        <thead>
          <tr>
            <th scope="col">项目</th>
            <th scope="col">预估</th>
            <th scope="col">实际</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">里程（米）</th>
            <td>{{ order.service_route.distance_m }}</td>
            <td>{{ order.actual_distance_m ?? "—" }}</td>
          </tr>
          <tr>
            <th scope="row">载客时长</th>
            <td>{{ tripTime(order.service_eta.duration_s) }}</td>
            <td>{{ tripTime(order.actual_duration_s) }}</td>
          </tr>
          <tr v-for="[key, label] in items" :key="key">
            <th scope="row">{{ label }}</th>
            <td>{{ order.estimated_fare_detail[key] }}</td>
            <td>{{ order.fare_detail[key] }}</td>
          </tr>
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">合计（元）</th>
            <td>{{ order.estimated_fare }}</td>
            <td>{{ order.actual_fare }}</td>
          </tr>
        </tfoot>
      </table>
      <small
        >费用单位为元。按下单时的计价规则
        {{ order.pricing_rule_id }} 结算，接驾和上车前等待不计费。</small
      >
      <small v-if="order.observation_source"
        >里程来源 ·
        {{
          order.observation_source === "SIMULATED" ? "模拟轨迹" : "设备定位"
        }}</small
      >
    </details>
    <template v-if="complete">
      <div class="paid" v-if="order.payment_status === 'SUCCEEDED'">
        <CircleCheckFilled />
        {{ zero ? "零元账单已确认" : "支付成功" }}
        <span v-if="!zero" class="channel">测试支付</span>
        <small v-if="order.paid_at"
          >北京时间 {{ businessTime.format(new Date(order.paid_at)) }}</small
        >
      </div>
      <div
        v-if="order.review_status === 'SUBMITTED' || review.confirmed"
        class="paid"
        role="status"
      >
        <CircleCheckFilled /> 已评价
      </div>
      <details v-else-if="order.review_status === 'AVAILABLE'" class="review">
        <summary>评价本次行程</summary>
        <ReviewForm
          :review="review"
          :disabled="disabled"
          :driver="order.driver?.display_name"
        />
      </details>
    </template>
    <template v-else>
      <div v-if="payment.error" role="alert" class="warning">
        {{ payment.error }}
      </div>
      <div v-if="!payment.busy && payment.message" role="status" class="notice">
        {{ payment.message }}
      </div>
      <button
        v-if="payment.action"
        class="primary"
        :disabled="disabled || payment.busy"
        @click="payment.submit"
      >
        {{ button }}
      </button>
      <small v-if="payment.action">{{
        zero ? "零元账单由系统确认，无需扣款。" : "测试支付 · 不会扣除真实资金"
      }}</small>
    </template>
  </section>
</template>

<style scoped>
.bill {
  margin: 16px 0;
  border: 1px solid #d6e6df;
  padding: 14px 16px;
  border-radius: 14px;
  font-size: 14px;
  font-variant-numeric: tabular-nums;
}
.amount,
.compare,
.paid {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px 8px;
}
.amount,
.compare {
  justify-content: space-between;
}
.amount {
  font-size: 16px;
  font-weight: 600;
}
.amount b {
  color: #106451;
  font-size: 28px;
}
.compare {
  color: #536a64;
}
.changes {
  margin-top: 6px;
  color: #235946;
  text-wrap: balance;
}
details,
.paid {
  border-top: 1px dashed #d2dfda;
  margin-top: 12px;
  padding-top: 10px;
}
summary {
  cursor: pointer;
  color: #106451;
  font-weight: 600;
}
table {
  border-collapse: collapse;
  width: 100%;
  font-size: 13px;
  margin: 8px 0;
  table-layout: fixed;
}
th,
td {
  text-align: right;
  padding: 4px 0;
}
th:first-child {
  text-align: left;
  width: 37%;
}
tbody th {
  font-weight: 400;
}
tfoot {
  border-top: 1px solid #d2dfda;
  font-weight: 600;
}
small {
  display: block;
  color: #59706a;
  font-size: 12px;
}
.notice,
.warning {
  margin-top: 10px;
  color: #805114;
}
.warning {
  color: #9e3921;
}
.primary {
  margin: 12px 0 6px;
  min-height: 46px;
  height: auto;
  padding: 8px;
}
.primary + small {
  text-align: center;
}
.paid {
  color: #106451;
  font-weight: 600;
}
.paid svg {
  width: 18px;
  height: 18px;
}
.paid small {
  font-weight: 400;
}
.channel {
  border-radius: 4px;
  padding: 1px 6px;
  background: #edf7ee;
  font-size: 12px;
}
.review summary {
  padding: 3px 0;
}
@media (max-width: 400px) {
  .bill {
    padding: 12px;
  }
  .compare {
    font-size: 13px;
  }
}
</style>
