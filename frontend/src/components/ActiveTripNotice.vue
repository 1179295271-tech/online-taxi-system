<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { driverRating } from "./driverRating";
import { get, type Types } from "../api/http";
const emit = defineEmits<{ snapshot: [order: Types["OrderDTO"] | null] }>();
const current = ref<Types["OrderDTO"] | null>(),
  failed = ref(false);
let alive = true,
  busy = false,
  timer: ReturnType<typeof setTimeout>;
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
    <RouterLink :to="'/passenger/orders/' + current.id"
      >查看行程与处理进度</RouterLink
    >
  </section>
  <p v-if="failed" role="status">
    未能核实当前行程，<button @click="load">重试</button
    >，也可在历史订单中查看。
  </p>
</template>
