<script setup lang="ts">
import { computed, watch } from "vue";
import { useRoute } from "vue-router";
import { passengerSummary } from "../../api/passenger";
import { useAuth } from "../../stores/auth";
import { sampleOrder } from "./fixtures";
import { businessTime, etaDisplay, orderLabels, pageNumber } from "./trip";
import { useQuery } from "./useQuery";

const route = useRoute();
const auth = useAuth();
const current = computed(() => pageNumber(route.query.page));
const id = computed(() => route.params.id);
const sample = computed(() =>
  auth.demo && id.value === "example" ? sampleOrder : null,
);
const { data, loading, failed, load } = useQuery(async () => {
  if (sample.value) return sample.value;
  if (typeof id.value === "string")
    return passengerSummary(id.value, current.value);
});
watch([id, current], load, { immediate: true });
const pickup = computed(() => etaDisplay(sample.value?.pickup_eta ?? null));
const service = computed(() => etaDisplay(sample.value?.service_eta ?? null));
</script>
<template>
  <h1>订单详情</h1>
  <section class="panel">
    <p v-if="loading" role="status">正在加载订单…</p>
    <p v-else-if="failed" role="alert">
      订单加载失败。 <button class="link" @click="load">重新加载</button>
    </p>
    <p v-else-if="!data">未在当前列表找到这笔订单，请返回历史行程重新选择。</p>
    <template v-else>
      <h2>
        {{
          sample
            ? "模拟订单 · " + sample.display_status
            : orderLabels[data.status]
        }}
      </h2>
      <p>订单号 {{ data.order_no }}</p>
      <template v-if="sample">
        <p>固定示例，以下均为模拟数据，不会生成真实行程。</p>
        <dl>
          <dt>司机与车辆</dt>
          <dd v-if="sample.driver && sample.vehicle">
            {{ sample.driver.display_name }}　{{ sample.vehicle.plate_no }}
          </dd>
          <dd v-else>暂未分配</dd>
          <dt>接驾</dt>
          <dd v-if="sample.started_at">已上车，接驾结束</dd>
          <dd v-else-if="sample.arrived_at">司机已到达</dd>
          <dd v-else-if="pickup">
            预计 {{ pickup.arrival }} 到达<br />
            {{ pickup.source }} · {{ pickup.minutes }} 分钟<br />
            <small>更新于 {{ pickup.updated }}</small>
          </dd>
          <dd v-else>暂无接驾时间</dd>
          <dt>送达路线</dt>
          <dd>
            {{
              sample.service_route.source === "SELF_DIJKSTRA"
                ? "自主规划"
                : "高德参考"
            }}
            · {{ sample.service_route.distance_m }} 米
          </dd>
          <dt>预计送达</dt>
          <dd v-if="service">
            {{ service.arrival }}<br />
            {{ service.source }} · {{ service.minutes }} 分钟<br />
            <small>更新于 {{ service.updated }}</small>
          </dd>
          <dd v-else>暂无送达时间</dd>
          <dt>位置更新</dt>
          <dd v-if="sample.position_updated_at && sample.position_source">
            {{
              sample.position_source === "SIMULATED" ? "模拟位置" : "设备定位"
            }}
            · 非实时<br />{{
              businessTime.format(new Date(sample.position_updated_at))
            }}
          </dd>
          <dd v-else>暂无位置</dd>
          <dt>预估费用</dt>
          <dd>¥{{ sample.estimated_fare }}</dd>
          <dt>实际费用</dt>
          <dd>
            {{ data.actual_fare === null ? "待结算" : "¥" + data.actual_fare }}
          </dd>
        </dl>
        <p>时间按北京时间显示。</p>
      </template>
      <template v-else>
        <p>
          实际费用
          {{ data.actual_fare === null ? "暂无金额" : "¥" + data.actual_fare }}
        </p>
        <p>目前只提供订单摘要，详细行程暂未开放。</p>
      </template>
    </template>
    <RouterLink
      class="link"
      :to="{ path: '/passenger/history', query: { page: current } }"
      >返回历史行程</RouterLink
    >
  </section>
</template>
<style scoped>
.panel {
  overflow-wrap: anywhere;
}
dl {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 14px 18px;
  border-block: 1px solid #e1e9e7;
  padding: 20px 0;
}
dt {
  color: #59706a;
}
dd {
  margin: 0;
  text-align: right;
  font-weight: 600;
}
</style>
