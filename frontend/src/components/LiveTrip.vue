<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { guidance } from "../api/experience";
import type { Types } from "../api/http";
import TripMap from "./TripMap.vue";
import {
  deliveryEstimate,
  etaDisplay,
  positionFreshness,
} from "../views/passenger/trip";
type TripOrder = Pick<
  Types["OrderDTO"],
  | "id"
  | "version"
  | "status"
  | "pickup_note"
  | "origin"
  | "destination"
  | "service_route"
  | "service_eta"
  | "ended_at"
>;
const props = defineProps<{
  order: TripOrder;
  driver?: boolean;
  scenarioId?: string;
  showArrival?: boolean;
  preview?: boolean;
}>();
const emit = defineEmits<{ changed: [] }>();
const data = ref<Types["LiveGuidance"]>(),
  error = ref(""),
  busy = ref(false),
  now = ref(Date.now());
let timer: ReturnType<typeof setTimeout>,
  clock: ReturnType<typeof setInterval>,
  generation = 0,
  alive = true;
const fresh = computed(
  () =>
    data.value?.position_at &&
    !data.value.stale &&
    !positionFreshness(data.value.position_at, now.value)?.stale,
);
const estimate = computed(() =>
  fresh.value ? etaDisplay(data.value?.eta ?? null) : null,
);
const arrival = computed(() =>
  deliveryEstimate(
    props.order.status,
    props.order.service_eta,
    fresh.value ? data.value?.delivery_eta : null,
  ),
);
const route = computed(() =>
  fresh.value && data.value?.route
    ? data.value.route.polyline
    : pickup.value
      ? []
      : props.order.service_route.polyline,
);
const pickup = computed(() =>
  ["ACCEPTED", "ARRIVED"].includes(props.order.status),
);
const arrivalText = computed(() => {
  if (arrival.value) return arrival.value.arrival;
  if (props.preview || !(pickup.value || props.order.status === "IN_TRIP"))
    return "暂无预计";
  if (error.value) return "实时预计暂不可用";
  return fresh.value ? "实时路况暂不可用" : "等待司机最新定位";
});
const target = computed(() =>
  pickup.value ? props.order.origin : props.order.destination,
);
const navigation = computed(
  () =>
    `https://uri.amap.com/navigation?to=${target.value.longitude},${target.value.latitude},${encodeURIComponent(target.value.name)}&mode=car&coordinate=gaode&src=tongtu`,
);
async function load() {
  clearTimeout(timer);
  if (
    props.preview ||
    busy.value ||
    document.hidden ||
    !["ACCEPTED", "ARRIVED", "IN_TRIP"].includes(props.order.status)
  )
    return;
  const current = ++generation,
    id = props.order.id;
  busy.value = true;
  try {
    const result = await guidance(id, props.scenarioId);
    if (alive && current === generation && id === props.order.id) {
      if (
        result.order_version === props.order.version &&
        result.status === props.order.status
      )
        data.value = result;
      else {
        data.value = undefined;
        emit("changed");
      }
      error.value = "";
    }
  } catch {
    if (alive && current === generation) {
      data.value = undefined;
      error.value = "实时路线更新失败，请重试。";
    }
  } finally {
    busy.value = false;
    if (alive)
      timer = setTimeout(
        () => void load(),
        current !== generation
          ? 0
          : data.value?.position_source === "SIMULATED"
            ? 2500
            : 10000,
      );
  }
}
watch(
  () => [props.order.id, props.order.version],
  () => {
    generation++;
    data.value = undefined;
    if (!busy.value) void load();
  },
);
onMounted(() => {
  document.addEventListener("visibilitychange", visible);
  void load();
  clock = setInterval(() => (now.value = Date.now()), 1000);
});
onUnmounted(() => {
  document.removeEventListener("visibilitychange", visible);
  alive = false;
  generation++;
  clearTimeout(timer);
  clearInterval(clock);
});
function visible() {
  if (!document.hidden) void load();
  else clearTimeout(timer);
}
</script>
<template>
  <section class="live-trip">
    <div class="row">
      <h3>{{ pickup ? "司机接驾" : "实时行程" }}</h3>
      <button v-if="!preview" :disabled="busy" @click="load">
        {{ busy ? "更新中…" : "刷新路线" }}
      </button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="!preview" role="status">
      {{
        data?.message ||
        (["ACCEPTED", "ARRIVED", "IN_TRIP"].includes(order.status)
          ? "正在获取最新行程"
          : "当前状态暂无实时接驾路线")
      }}<span v-if="data?.position && !fresh">
        · 位置已过期，暂停显示动态ETA</span
      >
    </p>

    <p v-if="driver && pickup && order.pickup_note" class="meetup">
      <strong>碰面说明</strong> · {{ order.pickup_note }}
    </p>
    <TripMap
      :follow-vehicle="!preview"
      :auto-load="!preview"
      :camera-key="`${order.id}:${pickup ? 'PICKUP' : 'SERVICE'}:${route.length ? 'READY' : data?.position ? 'LOCATED' : 'WAITING'}`"
      :origin="order.origin"
      :destination="pickup ? undefined : order.destination"
      :pickup-only="pickup"
      :route="route"
      :travelled-paths="data?.travelled_paths"
      :position="data?.position ?? undefined"
      :position-stale="!fresh"
    >
      <template v-if="showArrival" #overlay>
        <div class="arrival-badge">
          <span
            >{{
              order.status === "CANCELLED" || order.ended_at
                ? "原预计送达时间："
                : "预计送达时间："
            }}<b>{{ arrivalText }}</b></span
          >
          <small v-if="arrival"
            >{{ arrival.basis }} · {{ arrival.minutes }} 分钟</small
          >
        </div>
      </template>
    </TripMap>
    <p v-if="showArrival && arrival" class="arrival-source">
      {{ arrival.source }} · 更新于 {{ arrival.updated }}（北京时间）
    </p>
    <p v-if="estimate && (!showArrival || pickup)">
      <b
        >{{ pickup ? "预计接驾" : "剩余行程" }} {{ estimate.minutes }} 分钟 ·
        {{ estimate.arrival }} {{ pickup ? "司机到达" : "预计送达" }}</b
      ><small
        >{{ estimate.source }} · 更新于
        {{ estimate.updated }}；随定位约10秒刷新，非计费依据</small
      >
    </p>
    <small v-if="data?.position_at"
      >位置采集于
      {{ new Date(data.position_at).toLocaleTimeString("zh-CN") }}</small
    >
    <a
      v-if="driver && ['ACCEPTED', 'ARRIVED', 'IN_TRIP'].includes(order.status)"
      :href="navigation"
      target="_blank"
      rel="noopener noreferrer"
      >用高德导航到{{ pickup ? "上车点" : "目的地" }} ↗</a
    >
    <small v-if="driver"
      >导航将目标地点交给高德；请停车后操作，浏览器内不提供语音导航。</small
    >
    <small
      >动态路线只用于引导，不修改下单时锁定的价格；实际费用仍按可信行程观测结算。</small
    >
  </section>
</template>
<style scoped>
.arrival-badge {
  position: absolute;
  bottom: 10px;
  left: 10px;
  z-index: 3;
  max-width: calc(100% - 20px);
  padding: 7px 10px;
  border-radius: 9px;
  background: #fffffff5;
  color: #164b3b;
  box-shadow: 0 2px 8px #173a2524;
  pointer-events: none;
  font-size: 12px;
}
.arrival-badge small {
  margin: 2px 0 0;
}
.arrival-source {
  font-size: 12px;
}
.live-trip {
  border: 1px solid #dbe7e2;
  border-radius: 12px;
  padding: 14px;
  margin: 14px 0;
  min-width: 0;
}
.row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
}
.row h3 {
  margin: 0;
}
p {
  font-size: 13px;
  color: #3f6658;
}
small {
  display: block;
  color: #79857f;
  font-size: 11px;
  margin: 7px 0;
}
.warning {
  color: #b96b22;
}
a {
  display: inline-block;
  padding: 9px;
  background: #eef6f1;
  border-radius: 8px;
  color: #176e57;
}
</style>
