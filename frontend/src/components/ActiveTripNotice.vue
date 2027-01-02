<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { guidance } from "../api/experience";
import { etaDisplay } from "../views/passenger/trip";
import { driverRating } from "./driverRating";
import { get, type Types } from "../api/http";
const emit = defineEmits<{ snapshot: [order: Types["OrderDTO"] | null] }>();
const current = ref<Types["OrderDTO"] | null>(),
  failed = ref(false);
let alive = true,
  busy = false,
  timer: ReturnType<typeof setTimeout>;
const arrival = ref<ReturnType<typeof etaDisplay>>(null);
let lastGuidance = 0;
let previousLeg = "";
async function load() {
  clearTimeout(timer);
  if (!alive || busy || document.hidden) return;
  busy = true;
  try {
    const result = await get<Types["OrderDTO"] | null>("/me/active-order", {
      mode: "ALL",
    });
    if (alive) {
      current.value = result;
      emit("snapshot", result);
      failed.value = false;
      const leg = result ? result.id + ":" + result.status : "";
      if (leg !== previousLeg) {
        arrival.value = null;
        lastGuidance = 0;
      }
      previousLeg = leg;
      if (
        result &&
        ["ACCEPTED", "IN_TRIP"].includes(result.status) &&
        Date.now() - lastGuidance >= 10000
      ) {
        lastGuidance = Date.now();
        const live = await guidance(result.id).catch(() => null);
        if (alive)
          arrival.value =
            live && !live.stale && live.status === result.status
              ? etaDisplay(live.eta)
              : null;
      }
    }
  } catch {
    if (alive) failed.value = true;
  } finally {
    busy = false;
    if (alive && !document.hidden) {
      const tracking = ["ACCEPTED", "ARRIVED", "IN_TRIP"].includes(
        current.value?.status ?? "",
      );
      timer = setTimeout(() => void load(), tracking ? 3000 : 12000);
    }
  }
}
const visible = () => {
  if (!document.hidden) void load();
  else clearTimeout(timer);
};
onMounted(() => {
  void load();
  document.addEventListener("visibilitychange", visible);
});
onUnmounted(() => {
  alive = false;
  clearTimeout(timer);
  document.removeEventListener("visibilitychange", visible);
});
</script>
<template>
  <section v-if="current" class="panel" aria-label="恢复未完成行程">
    <b>{{
      current.scenario_id
        ? "示例行程 · " + current.display_status
        : "当前行程 · " + current.display_status
    }}</b>
    <p>{{ current.origin.name }} → {{ current.destination.name }}</p>
    <p v-if="current.driver">
      {{ current.driver.display_name }} · 司机评分
      {{ driverRating(current.driver.average_score) }}
    </p>
    <p
      v-if="
        current.vehicle &&
        ['ACCEPTED', 'ARRIVED', 'IN_TRIP'].includes(current.status)
      "
    >
      车牌 <strong>{{ current.vehicle.plate_no }}</strong>
    </p>
    <p
      v-if="current.status === 'ARRIVED' && current.boarding_code"
      class="boarding"
    >
      本单上车码 <strong>{{ current.boarding_code }}</strong>
    </p>
    <p
      v-else-if="current.status === 'ACCEPTED' || current.status === 'IN_TRIP'"
    >
      {{ current.status === "ACCEPTED" ? "预计接驾" : "预计送达" }} ·
      {{ arrival ? arrival.arrival : "等待最新位置与路线" }}
      <small v-if="arrival"
        >{{ arrival.source }} · {{ arrival.updated }} 更新</small
      >
    </p>
    <RouterLink :to="'/passenger/orders/' + current.id"
      >查看行程与处理进度</RouterLink
    >
  </section>
  <p v-if="failed" role="status">
    未能核实当前行程，<button @click="load">重试</button
    >，也可在历史订单中查看。
  </p>
</template>
<style scoped>
.boarding {
  background: #edf8f3;
  color: #155b46;
  padding: 0.7rem 1rem;
  border-radius: 0.6rem;
}
.boarding strong {
  letter-spacing: 0.18em;
  font-size: 1.4rem;
  margin-left: 0.5rem;
}
small {
  display: block;
  color: #526860;
}
</style>
