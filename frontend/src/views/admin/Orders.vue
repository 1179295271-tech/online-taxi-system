<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import type { Types } from "../../api/http";
import { businessTime, orderLabels } from "../passenger/trip";
import { adminRange, useAdminOrders } from "./useMonitor";
import { getOrder } from "../../api/order";
import LiveTrip from "../../components/LiveTrip.vue";

const { data, loading, error, load } = useAdminOrders();
const start = ref("");
const end = ref("");
const status = ref<"" | Types["OrderStatus"]>("");
const orderType = ref<"" | Types["OrderType"]>("");
const orderNo = ref("");
const abnormal = ref(false);
const page = ref(1);
const selected = ref<Types["OrderDTO"]>(),
  detailBusy = ref(false),
  detailError = ref("");
async function inspect(id: string) {
  if (detailBusy.value) return;
  detailBusy.value = true;
  detailError.value = "";
  try {
    selected.value = await getOrder(id);
  } catch {
    detailError.value = "行程详情加载失败，请重试";
  } finally {
    detailBusy.value = false;
  }
}
const invalid = computed(
  () => !!start.value && !!end.value && start.value > end.value,
);
const billingLabels: Record<Types["BillingStatus"], string> = {
  NOT_READY: "未开始",
  OBSERVING: "观测中",
  REVIEW_REQUIRED: "观测待核查",
  FROZEN: "账单已冻结",
};
const paymentLabels: Record<Types["PaymentStatus"], string> = {
  CREATED: "已创建",
  PROCESSING: "处理中",
  UNKNOWN: "待核实",
  FAILED: "失败",
  SUCCEEDED: "成功",
};
const time = (value: string) => businessTime.format(new Date(value));

async function search(reset = true) {
  if (invalid.value) return;
  if (reset) page.value = 1;
  await load({
    ...adminRange(start.value, end.value),
    status: status.value || undefined,
    order_type: orderType.value || undefined,
    order_no: orderNo.value.trim() || undefined,
    abnormal: abnormal.value ? true : undefined,
    page: page.value,
  });
}
async function go(target: number) {
  page.value = target;
  await search(false);
}
onMounted(() => search());
</script>
<template>
  <h1>订单监控</h1>
  <section v-if="selected" class="panel">
    <b>行程监控 · {{ selected.order_no }}</b>
    <button @click="selected = undefined">收起行程</button>
    <button :disabled="detailBusy" @click="inspect(selected.id)">
      刷新订单
    </button>
    <LiveTrip
      :key="selected.id"
      :order="selected"
      @changed="inspect(selected.id)"
    />
    <small
      >只在订单履约期间显示所属司机位置；定位过期不展示动态ETA。异常可通过后台工单处理。</small
    >
  </section>
  <p v-if="detailError" role="alert">{{ detailError }}</p>
  <form class="panel filters" @submit.prevent="search()">
    <label>开始日期<input v-model="start" type="date" /></label>
    <label>结束日期<input v-model="end" type="date" /></label>
    <label
      >状态
      <select v-model="status">
        <option value="">全部状态</option>
        <option v-for="(label, key) in orderLabels" :key="key" :value="key">
          {{ label }}
        </option>
      </select>
    </label>
    <label
      >类型
      <select v-model="orderType">
        <option value="">全部类型</option>
        <option value="IMMEDIATE">即时</option>
        <option value="RESERVATION">预约</option>
      </select>
    </label>
    <label
      >订单号<input
        v-model="orderNo"
        type="text"
        maxlength="40"
        placeholder="完整订单号"
    /></label>
    <label class="check"
      ><input v-model="abnormal" type="checkbox" /> 仅看异常</label
    >
    <button :disabled="loading || invalid">查询</button>
  </form>
  <p v-if="invalid" class="warning" role="alert">开始日期不能晚于结束日期。</p>
  <small v-else
    >按下单时间筛选（北京时间，含结束当天）；异常 =
    观测待核查或有未结工单。</small
  >
  <p v-if="error" class="warning" role="alert">
    {{ error }}
    <button class="link" :disabled="loading" @click="search(false)">
      重新加载
    </button>
  </p>
  <p v-if="loading && !data" role="status">正在加载订单…</p>
  <template v-if="data">
    <p v-if="!data.items.length">没有符合条件的订单。</p>
    <article v-for="order of data.items" :key="order.id" class="panel order">
      <div class="row">
        <h2>{{ order.order_no }} · {{ order.display_status }}</h2>
        <span class="tag">{{
          order.order_type === "IMMEDIATE" ? "即时" : "预约"
        }}</span>
      </div>
      <p
        v-if="
          order.billing_status === 'REVIEW_REQUIRED' || order.open_tickets > 0
        "
        class="warning"
        role="alert"
      >
        异常：{{
          [
            order.billing_status === "REVIEW_REQUIRED" ? "存在待核查观测" : "",
            order.open_tickets > 0 ? `有 ${order.open_tickets} 条未结工单` : "",
          ]
            .filter(Boolean)
            .join("；")
        }}
      </p>
      <dl>
        <dt>下单时间</dt>
        <dd>{{ time(order.created_at) }}</dd>
        <template v-if="order.appointment_at">
          <dt>预约出发</dt>
          <dd>{{ time(order.appointment_at) }}</dd>
        </template>
        <dt>乘客</dt>
        <dd>{{ order.passenger_name }}</dd>
        <dt>司机与车辆</dt>
        <dd v-if="order.driver_id">
          {{ order.driver_name }}　{{ order.vehicle_plate ?? "—" }}
        </dd>
        <dd v-else>未分配</dd>
        <dt>预估 / 实际费用</dt>
        <dd>
          ¥{{ order.estimated_fare }} /
          {{ order.actual_fare !== null ? "¥" + order.actual_fare : "未结算" }}
        </dd>
        <dt>计费状态</dt>
        <dd>
          {{ billingLabels[order.billing_status] }}
          <template v-if="order.billing_review_reason"
            >（{{ order.billing_review_reason }}）</template
          >
        </dd>
        <dt>支付</dt>
        <dd>
          {{
            order.payment_status
              ? paymentLabels[order.payment_status]
              : "无支付记录"
          }}
        </dd>
        <dt>未结工单</dt>
        <dd>{{ order.open_tickets }}</dd>
      </dl>
      <button :disabled="detailBusy" @click="inspect(order.id)">
        查看路线与实时接驾
      </button>
      <details>
        <summary>状态轨迹（{{ order.status_history.length }} 条）</summary>
        <ol>
          <li
            v-for="(entry, index) of order.status_history"
            :key="index"
            class="row"
          >
            <span>{{ orderLabels[entry.to_status] }}（{{ entry.event }}）</span>
            <small>{{ time(entry.occurred_at) }} · {{ entry.reason }}</small>
          </li>
        </ol>
      </details>
    </article>
    <div class="row paging" v-if="data.total > data.page_size">
      <button
        class="link"
        :disabled="loading || data.page <= 1"
        @click="go(data.page - 1)"
      >
        上一页
      </button>
      <small>第 {{ data.page }} 页 · 共 {{ data.total }} 条</small>
      <button
        class="link"
        :disabled="loading || data.page * data.page_size >= data.total"
        @click="go(data.page + 1)"
      >
        下一页
      </button>
    </div>
  </template>
  <RouterLink class="link back" to="/admin">返回后台首页</RouterLink>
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
.filters .check {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 40px;
}
.order {
  margin-top: 16px;
  overflow-wrap: anywhere;
}
.row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
dl {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 8px 16px;
}
dt,
small {
  color: #59706a;
}
small {
  display: block;
  font-size: 13px;
  font-weight: 400;
}
dd {
  margin: 0;
  text-align: right;
  font-weight: 600;
}
ol {
  margin: 8px 0 0;
  padding-left: 20px;
}
li {
  margin: 6px 0;
}
.warning {
  color: #a43b20;
}
</style>
