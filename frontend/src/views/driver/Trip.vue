<script setup lang="ts">
import { computed } from "vue";
import TripMap from "../../components/TripMap.vue";
import { useAuth } from "../../stores/auth";
import { businessTime, etaDisplay } from "../passenger/trip";
import { useTrip } from "./useTrip";
import LiveTrip from "../../components/LiveTrip.vue";
import TripSupport from "../../components/TripSupport.vue";
import DriverTracking from "../../components/DriverTracking.vue";

const auth = useAuth();
const {
  order,
  loading,
  busy,
  error,
  notice,
  denied,
  polling,
  streamConnected,
  canArrive,
  canStart,
  canEnd,
  refresh,
  arrive,
  start,
  end,
} = useTrip(() => (auth.user?.role === "DRIVER" ? auth.user.id : undefined));
const service = computed(() => etaDisplay(order.value?.service_eta ?? null));
const time = (value: string) => businessTime.format(new Date(value));
const mapReady = computed(
  () =>
    !!order.value &&
    order.value.origin.coord_system === "GCJ02" &&
    order.value.destination.coord_system === "GCJ02" &&
    order.value.service_route.polyline.every((p) => p.coord_system === "GCJ02"),
);
const actual = computed(() => {
  const o = order.value;
  if (!o) return null;
  return {
    distance:
      o.actual_distance_m === null
        ? "—"
        : `${(o.actual_distance_m / 1000).toFixed(2)} 公里`,
    duration:
      o.actual_duration_s === null
        ? "—"
        : `${Math.round(o.actual_duration_s / 60)} 分钟`,
    fare: o.actual_fare === null ? "待结算" : `¥${o.actual_fare}`,
  };
});
const observationSource = computed(() => {
  const source = order.value?.observation_source;
  if (!source) return "暂无观测";
  return source === "SIMULATED" ? "模拟观测" : "设备定位观测";
});
</script>
<template>
  <h1>司机履约</h1>
  <p v-if="error" class="warning" role="alert">
    {{ error }}
    <button
      v-if="!denied"
      class="link"
      :disabled="loading || busy"
      @click="refresh"
    >
      重新加载
    </button>
  </p>
  <p v-if="loading && !order" role="status">正在加载行程…</p>
  <div v-if="order" class="columns">
    <section v-if="order.driver_simulation" class="panel">
      <h2>本单正在模拟运行</h2>
      <RouterLink :to="'/driver/simulation/orders/' + order.id"
        >继续模拟行程 →</RouterLink
      >
    </section>
    <section v-else-if="order.scenario_id" class="panel">
      <h2>这是模拟场景订单</h2>
      <p>请在独立模拟场景中进行接驾、上车和行驶控制。</p>
      <RouterLink to="/driver/simulation">进入司机模拟场景 →</RouterLink>
    </section>
    <template v-else>
      <DriverTracking />
      <div class="panel">
        <LiveTrip :order="order" driver /><TripSupport :order="order" />
      </div>
      <section class="panel">
        <div class="row">
          <h2 aria-live="polite">
            {{ order.display_status }} · {{ order.order_no }}
          </h2>
          <button class="link" :disabled="loading || busy" @click="refresh">
            刷新状态
          </button>
        </div>
        <small v-if="streamConnected">实时推送已连接</small>
        <small v-else-if="polling">等待期间每 3 秒自动刷新</small>
        <p v-if="order.simulated" class="simulation">含教学模拟数据</p>
        <p
          v-if="order.billing_status === 'REVIEW_REQUIRED'"
          class="warning"
          role="alert"
        >
          观测待核查：{{
            order.billing_review_reason || "存在异常观测"
          }}。行程保持进行中， 请继续上报位置或等待工单处理。
        </p>
        <div class="route">
          <div><span>起</span>{{ order.origin.name }}</div>
          <div><span>终</span>{{ order.destination.name }}</div>
        </div>
        <div class="row actions">
          <RouterLink
            v-if="auth.demo && order.status === 'ACCEPTED'"
            class="link"
            :to="'/driver/simulation/orders/' + order.id"
            >模拟运行这单 →</RouterLink
          >
          <button v-if="canArrive" :disabled="busy" @click="arrive">
            到达上车点
          </button>
          <button v-if="canStart" :disabled="busy" @click="start">
            开始载客
          </button>
          <button v-if="canEnd" class="danger" :disabled="busy" @click="end">
            结束载客
          </button>
        </div>
        <p v-if="notice" role="status" class="warning">{{ notice }}</p>
        <dl>
          <dt>接单时间</dt>
          <dd>{{ order.accepted_at ? time(order.accepted_at) : "—" }}</dd>
          <dt>到达上车点</dt>
          <dd>{{ order.arrived_at ? time(order.arrived_at) : "尚未到达" }}</dd>
          <dt>开始载客</dt>
          <dd>{{ order.started_at ? time(order.started_at) : "尚未开始" }}</dd>
          <dt>结束载客</dt>
          <dd>{{ order.ended_at ? time(order.ended_at) : "尚未结束" }}</dd>
        </dl>
        <small>时间按北京时间显示。订单号 {{ order.order_no }}</small>
      </section>
      <section class="panel">
        <h2>接驾与送达路线</h2>
        <p>
          {{
            order.service_route.source === "SELF_DIJKSTRA"
              ? "自主规划"
              : "高德参考"
          }}
          · {{ order.service_route.distance_m }} 米
        </p>
        <TripMap
          v-if="mapReady"
          :origin="order.origin"
          :destination="order.destination"
          :route="order.service_route.polyline"
        />
        <template v-if="service">
          <div>预计送达 {{ service.arrival }}</div>
          <small
            >{{ service.source }} · {{ service.minutes }} 分钟 · 更新于
            {{ service.updated }}</small
          >
        </template>
        <p v-else>暂无送达时间预测</p>
        <h3>预估（下单时锁定）</h3>
        <p>预估费用 ¥{{ order.estimated_fare }}</p>
        <h3>实际观测（服务端）</h3>
        <dl>
          <dt>载客里程</dt>
          <dd>{{ actual?.distance }}</dd>
          <dt>载客时长</dt>
          <dd>{{ actual?.duration }}</dd>
          <dt>实际费用</dt>
          <dd>{{ actual?.fare }}</dd>
          <template v-if="order.fare_difference !== null">
            <dt>与预估差额</dt>
            <dd>¥{{ order.fare_difference }}</dd>
          </template>
          <dt>观测来源</dt>
          <dd>{{ observationSource }}</dd>
        </dl>
      </section>
    </template>
  </div>
  <p v-if="!order && !loading && !denied && !error">暂无进行中的订单。</p>
  <RouterLink class="link back" to="/driver">返回司机工作台</RouterLink>
</template>
<style scoped>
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
.actions {
  justify-content: flex-start;
  margin-top: 14px;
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
.danger {
  border: 1px solid #e6baae;
  border-radius: 10px;
  padding: 9px 16px;
  color: #a43b20;
  font-weight: 600;
}
.warning {
  color: #a43b20;
}
</style>
