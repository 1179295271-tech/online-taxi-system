<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { get, type Types } from "../api/http";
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
      failed.value = false;
    }
  } catch {
    if (alive) failed.value = true;
  } finally {
    busy = false;
    if (alive) timer = setTimeout(() => void load(), 12000);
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
        ? "另有一笔模拟场景订单"
        : "您有一笔" + current.display_status + "的实际订单"
    }}</b>
    <p>{{ current.origin.name }} → {{ current.destination.name }}</p>
    <RouterLink
      :to="
        current.scenario_id
          ? '/passenger/simulation'
          : '/passenger/orders/' + current.id
      "
      >{{
        current.scenario_id
          ? "进入模拟场景处理；处理完毕后可下实际订单 →"
          : "继续行程 / 查看接驾 / 支付与帮助 →"
      }}</RouterLink
    >
  </section>
  <p v-if="failed" role="status">
    未能核实当前行程，<button @click="load">重试</button
    >，也可在历史订单中查看。
  </p>
</template>
