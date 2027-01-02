<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { Refresh } from "@element-plus/icons-vue";
import { useAuth } from "../../stores/auth";
import { sampleOrder } from "./fixtures";
import { historyQuery, historySearch } from "./historyFilters";
import {
  businessTime,
  etaDisplay,
  orderLabels,
  pageNumber,
  positionFreshness,
} from "./trip";
import { useOrderDetail } from "./useOrderDetail";
import ChangeDestination from "./ChangeDestination.vue";
import SharePanel from "./SharePanel.vue";
import ReviewForm from "./ReviewForm.vue";
import { driverRating } from "../../components/driverRating";
import OrderBill from "./OrderBill.vue";
import LiveTrip from "../../components/LiveTrip.vue";
import TripSupport from "../../components/TripSupport.vue";

const route = useRoute();
const auth = useAuth();
const sample = computed(() => auth.demo && route.params.id === "example");
const back = computed(() => ({
  path: "/passenger/history",
  query: {
    ...historyQuery(historySearch(route.query), pageNumber(route.query.page)),
  },
}));
const {
  order,
  payment,
  review,
  denied,
  loading,
  error,
  notice,
  refresh,
  polling,
  streamConnected,
  canCancel,
  cancelling,
  confirming,
  reason,
  validReason,
  cancel,
} = useOrderDetail(
  () => route.params.id,
  () => (auth.user?.role === "PASSENGER" ? auth.user.id : undefined),
);
const data = computed(() => (sample.value ? sampleOrder : order.value));
const cancelReasons = [
  "行程计划有变",
  "上车点或目的地填错",
  "等待时间过长",
  "联系不上司机",
  "司机要求取消",
  "已选择其他出行方式",
];
const cancelForm = ref<HTMLFormElement>();
watch(
  cancelForm,
  (form) => {
    if (!form) return;
    form.querySelector("textarea")?.focus({ preventScroll: true });
    form.scrollIntoView({ block: "nearest" });
  },
  { flush: "post" },
);
const billDialog = ref<HTMLDialogElement>();
const billOpen = ref(false);
watch(
  [() => order.value?.id, () => order.value?.status, billDialog],
  ([id, status, dialog], previous) => {
    if (!dialog) return;
    const justPaid =
      status === "COMPLETED" &&
      previous?.[0] === id &&
      previous[1] === "WAIT_PAYMENT" &&
      order.value?.review_status === "AVAILABLE";
    if ((status === "WAIT_PAYMENT" || justPaid) && !sample.value) {
      billOpen.value = true;
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.close();
      billOpen.value = false;
    }
  },
  { flush: "post" },
);
const pickup = computed(() => etaDisplay(data.value?.pickup_eta ?? null));
const time = (value: string) => businessTime.format(new Date(value));
// 位置 15 秒过期标旧：每秒推进时钟，按 position_updated_at 判断新鲜度。
const now = ref(Date.now());
let clock: ReturnType<typeof setInterval> | undefined;
onMounted(() => {
  now.value = Date.now();
  clock = setInterval(() => {
    now.value = Date.now();
  }, 1000);
});
onUnmounted(() => clearInterval(clock));
const freshness = computed(() =>
  positionFreshness(data.value?.position_updated_at, now.value),
);
const positionStale = computed(() => freshness.value?.stale === true);
const positionAgeText = computed(() => {
  if (!freshness.value) return "";
  const seconds = Math.floor(freshness.value.ageMs / 1000);
  return seconds < 1 ? "刚刚" : `${seconds} 秒前`;
});
</script>
<template>
  <h1>订单详情</h1>
  <p v-if="!sample && error" class="warning" role="alert">
    {{ error }}
    <button v-if="!denied" class="link" :disabled="loading" @click="refresh">
      重新加载
    </button>
  </p>
  <p v-if="loading && !data" role="status">正在加载订单…</p>
  <div v-if="data" class="columns">
    <div class="panel">
      <LiveTrip
        :key="data.id"
        :order="data"
        show-arrival
        :preview="sample"
        @changed="refresh"
      />
      <ChangeDestination
        v-if="!sample && order?.status === 'IN_TRIP'"
        :key="order.id"
        :order="order"
        @changed="refresh"
      />
      <TripSupport v-if="!sample && order" :order="order" />
    </div>
    <section class="panel">
      <div class="row">
        <h2 aria-live="polite">
          {{ sample ? "模拟订单 · " : "" }}{{ data.display_status }}
        </h2>
        <button
          v-if="!sample"
          class="link"
          :disabled="loading || cancelling || payment.busy || review.busy"
          @click="refresh"
        >
          <Refresh /> 刷新状态
        </button>
      </div>
      <small v-if="streamConnected">实时推送已连接</small>
      <small v-else-if="polling">每 3 秒自动刷新行程状态</small>
      <p v-if="sample">固定示例，以下均为模拟数据，不会生成真实行程。</p>
      <p v-else-if="!sample && order?.driver_simulation" class="simulation">
        司机正在使用模拟履约，本单按测试渠道结算。
      </p>
      <p v-else-if="data.simulated" class="simulation">含教学模拟数据</p>
      <RouterLink v-if="!sample && order?.scenario_id" to="/passenger"
        >示例行程 · 返回叫车首页 →</RouterLink
      >
      <details v-if="order?.scenario_id">
        <summary>司机联演码</summary>
        <code>{{ order.scenario_id }}</code>
      </details>
      <small v-if="data.status === 'SCHEDULED'">
        将于 {{ time(data.dispatch_at) }} 自动开始派单（预约出发前 15
        分钟），开始前可随时取消。
      </small>
      <div class="route">
        <div><span>起</span>{{ data.origin.name }}</div>
        <div><span>终</span>{{ data.destination.name }}</div>
      </div>
      <dialog
        ref="billDialog"
        aria-labelledby="bill-heading"
        class="payment-dialog"
        @close="billOpen = false"
      >
        <div class="row">
          <h2 id="bill-heading">
            {{
              order?.status === "COMPLETED"
                ? "支付成功 · 评价司机"
                : "已送达 · 待支付"
            }}
          </h2>
          <button class="link" @click="billDialog?.close()">
            {{
              order?.status === "COMPLETED"
                ? order.review_status === "SUBMITTED" || review.confirmed
                  ? "完成"
                  : "稍后评价"
                : "稍后处理"
            }}
          </button>
        </div>
        <template v-if="billOpen && order?.status === 'COMPLETED'">
          <p
            v-if="order.review_status === 'SUBMITTED' || review.confirmed"
            role="status"
          >
            匿名评价已提交
          </p>
          <ReviewForm
            v-else-if="order.review_status === 'AVAILABLE'"
            :review="review"
            :driver="order.driver?.display_name"
            :disabled="loading || !!error"
          />
        </template>
        <div id="arrived-bill"></div>
      </dialog>
      <Teleport to="#arrived-bill" :disabled="!billOpen" v-if="billDialog">
        <OrderBill
          v-if="
            !sample &&
            order &&
            (order.status === 'WAIT_PAYMENT' ||
              (order.status === 'COMPLETED' && !billOpen))
          "
          :key="order.id"
          :order="order"
          :payment="payment"
          :review="review"
          :disabled="loading || !!error"
        />
      </Teleport>
      <p
        v-if="data.billing_status === 'REVIEW_REQUIRED'"
        role="status"
        class="warning"
      >
        行程数据待核查，暂未生成账单，无需支付。
      </p>
      <dl>
        <dt>下单时间</dt>
        <dd>
          {{ time(data.created_at) }} ·
          {{ data.order_type === "IMMEDIATE" ? "即时" : "预约" }}
        </dd>
        <template v-if="data.appointment_at">
          <dt>预约出发</dt>
          <dd>{{ time(data.appointment_at) }}</dd>
          <dt>开始派单</dt>
          <dd>{{ time(data.dispatch_at) }}</dd>
          <dt>最晚接单</dt>
          <dd>{{ time(data.accept_deadline) }}</dd>
        </template>
        <template v-if="order?.boarding_code"
          ><dt>本单上车码</dt>
          <dd class="boarding-code">{{ order.boarding_code }}</dd></template
        >
        <template v-if="order?.pickup_note"
          ><dt>碰面说明</dt>
          <dd>{{ order.pickup_note }}</dd></template
        >
        <dt>司机与车辆</dt>
        <dd v-if="data.driver && data.vehicle">
          {{ data.driver.display_name }}　<span class="plate">{{
            data.vehicle.plate_no
          }}</span
          ><br />
          司机评分 {{ driverRating(data.driver.average_score) }} ·
          {{ data.driver.phone_masked }}
        </dd>
        <dd v-else>暂未分配</dd>
        <template v-if="data.started_at && data.ended_at">
          <dt>上车时间</dt>
          <dd>{{ time(data.started_at) }}</dd>
          <dt>送达时间</dt>
          <dd>{{ time(data.ended_at) }}</dd>
        </template>
        <template v-else-if="data.status !== 'CANCELLED'">
          <dt>接驾</dt>
          <dd v-if="data.started_at">已上车，接驾结束</dd>
          <dd v-else-if="data.arrived_at">司机已到达</dd>
          <dd v-else-if="pickup">
            预计 {{ pickup.arrival }} 到达<br />
            {{ pickup.source }} · {{ pickup.minutes }} 分钟<br />
            <small>更新于 {{ pickup.updated }}</small>
          </dd>
          <dd v-else>暂无接驾时间</dd>
          <dt>行程位置</dt>
          <dd v-if="data.position_updated_at && data.position">
            经度 {{ data.position.longitude.toFixed(5) }} · 纬度
            {{ data.position.latitude.toFixed(5) }}<br />
            {{ positionStale ? "位置已过期（超过 15 秒未更新）" : "位置有效" }}
            · {{ positionAgeText }}<br />{{ time(data.position_updated_at) }}
          </dd>
          <dd v-else>暂无位置</dd>
        </template>
        <template
          v-if="data.status !== 'WAIT_PAYMENT' && data.status !== 'COMPLETED'"
        >
          <dt>下单时预估费用</dt>
          <dd>¥{{ data.estimated_fare }}</dd>
          <dt>实际费用</dt>
          <dd>{{ data.status === "CANCELLED" ? "未产生账单" : "待结算" }}</dd>
        </template>
        <template v-if="data.cancel_reason">
          <dt>取消原因</dt>
          <dd>{{ data.cancel_reason }}</dd>
        </template>
      </dl>
      <small>订单号 {{ data.order_no }}</small>
      <template v-if="!sample && order">
        <nav
          v-if="order.status === 'COMPLETED' || order.status === 'CANCELLED'"
          class="trip-shortcuts"
        >
          <RouterLink :to="{ path: '/passenger', query: { repeat: order.id } }"
            >再叫一单</RouterLink
          >
          <RouterLink
            v-if="order.status === 'COMPLETED'"
            :to="{
              path: '/passenger',
              query: { repeat: order.id, direction: 'return' },
            }"
            >叫返程车</RouterLink
          >
          <RouterLink
            v-if="order.status === 'COMPLETED'"
            :to="{
              path: '/passenger/tickets',
              query: { order_id: order.id, kind: 'LOST_ITEM' },
            }"
            >找回遗失物品</RouterLink
          >
        </nav>
        <SharePanel :key="order.id" :order-id="order.id" />
        <RouterLink
          class="link ticket-link"
          :to="{ path: '/passenger/tickets', query: { order_id: order.id } }"
          >投诉与工单</RouterLink
        >
      </template>
      <small
        >计价规则 {{ data.pricing_rule_id }} · 报价编号
        {{ data.quote_id }}</small
      >
      <template v-if="data.status_history?.length">
        <h3>行程记录</h3>
        <ol>
          <li
            v-for="(entry, index) in data.status_history"
            :key="index"
            class="row"
          >
            <span>{{
              entry.event === "DESTINATION_CHANGED"
                ? entry.reason
                : orderLabels[entry.to_status]
            }}</span>
            <small>{{ time(entry.occurred_at) }}</small>
          </li>
        </ol>
      </template>
      <small>时间按北京时间显示。</small>
      <p v-if="notice" role="alert" class="warning">{{ notice }}</p>
      <div v-if="canCancel && !sample" class="cancel-actions">
        <button
          v-if="!confirming"
          class="danger"
          :disabled="!!error"
          @click="confirming = true"
        >
          取消订单
        </button>
        <form v-else ref="cancelForm" @submit.prevent="cancel">
          <div class="reason-options" aria-label="常用取消原因">
            <button
              v-for="item in cancelReasons"
              :key="item"
              type="button"
              :aria-pressed="reason === item"
              :disabled="cancelling"
              @click="reason = item"
            >
              {{ item }}
            </button>
          </div>
          <label
            >取消原因
            <textarea
              v-model="reason"
              rows="2"
              maxlength="200"
              required
              :disabled="cancelling"
              placeholder="请填写取消原因（最多 200 字）"
            />
          </label>
          <small>行程开始前可免费取消，确认后无法撤销。</small>
          <div class="row">
            <button
              type="button"
              class="link"
              :disabled="cancelling"
              @click="confirming = false"
            >
              保留订单
            </button>
            <button
              class="danger"
              :disabled="!validReason || cancelling || !!error"
            >
              {{ cancelling ? "正在取消…" : "确认取消" }}
            </button>
          </div>
        </form>
      </div>
    </section>
  </div>
  <RouterLink class="link back" :to="back">返回历史行程</RouterLink>
</template>
<style scoped>
.trip-shortcuts {
  display: flex;
  gap: 0.8rem 1.1rem;
  flex-wrap: wrap;
  margin: 1rem 0;
}
.boarding-code {
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.18em;
  font-weight: 700;
}
.reason-options {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
  margin-bottom: 0.6rem;
}
.reason-options button {
  border: 1px solid #ced8d6;
  background: white;
  color: #334a43;
  border-radius: 1rem;
  padding: 0.35rem 0.8rem;
}
.reason-options button[aria-pressed="true"] {
  border-color: #24745b;
  background: #e8f5ee;
}

.ticket-link {
  display: block;
  width: fit-content;
  margin: 12px 0 6px;
}
.payment-dialog {
  width: min(420px, calc(100% - 32px));
  max-height: 80dvh;
  overflow: auto;
  padding: 20px;
  border: 1px solid #d6e6df;
  border-radius: 16px;
  color: inherit;
}
.payment-dialog::backdrop {
  background: #132f2766;
}
.columns {
  clear: both;
}
.panel {
  min-width: 0;
  overflow-wrap: anywhere;
}
.row,
.route div {
  display: flex;
  align-items: center;
  gap: 10px;
}
.row {
  justify-content: space-between;
  flex-wrap: wrap;
}
.panel h2[aria-live] {
  font-size: 23px;
  color: #106451;
}
.panel .simulation {
  display: inline-block;
  color: #805114;
  font-size: 13px;
}
.route {
  padding: 14px 16px;
  border-radius: 12px;
  background: #edf7ee;
  font-weight: 600;
  margin-top: 12px;
}
.route div + div {
  margin-top: 10px;
}
.route span {
  background: #106451;
  color: white;
  border-radius: 50%;
  text-align: center;
  font-size: 13px;
  line-height: 24px;
  min-width: 24px;
}
.route div + div span {
  background: #fbd076;
  color: #583300;
}
dl {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 12px 16px;
  border-bottom: 1px solid #e1e9e7;
  padding-bottom: 16px;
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
.plate {
  display: inline-block;
  max-width: 100%;
}
.cancel-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid #e1e9e7;
}
.cancel-actions form {
  width: 100%;
  scroll-margin-block-end: calc(88px + env(safe-area-inset-bottom));
}
textarea {
  display: block;
  width: 100%;
  padding: 10px;
  margin: 8px 0;
  resize: vertical;
  border: 1px solid #ceddd6;
  font: inherit;
  border-radius: 10px;
  color: inherit;
}
.danger {
  border: 1px solid #e6baae;
  border-radius: 10px;
  padding: 9px 16px;
  min-height: 44px;
  color: #a43b20;
  font-weight: 600;
}
form .danger {
  background: #9e3921;
  color: white;
  border-color: #9e3921;
}
.warning,
.panel .warning {
  color: #a33a20;
}
h3 {
  font-size: 16px;
  margin: 18px 0 8px;
}
ol {
  padding: 0;
  margin: 0 0 14px;
}
li {
  padding: 5px 0;
  border-top: 1px solid #e1e9e7;
}
.back {
  display: inline-block;
  margin: 20px 0;
}
</style>
