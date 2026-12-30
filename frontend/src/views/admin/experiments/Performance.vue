<script setup lang="ts">
import { computed } from "vue";
import { type Json, fmt, obj, num, stages } from "./model";
const props = defineProps<{
  section: "routing" | "dispatch_performance";
  metric: Json;
}>();
const routing = props.section === "routing";
const timing = computed(() => obj(props.metric.milliseconds));
const total = computed(() =>
  routing ? obj(props.metric.latency_ms) : obj(timing.value.total),
);
const rounds = computed(() =>
  Array.isArray(props.metric.totals_ms) ? props.metric.totals_ms.map(num) : [],
);
const maximum = computed(() => {
  const times = rounds.value.filter((n): n is number => n !== null);
  return times.length ? Math.max(...times) : null;
});
</script>
<template>
  <div class="split chart-heading">
    <h3>{{ routing ? "最短路正确性" : "完整派单耗时" }}</h3>
    <span
      class="pill"
      :class="{
        ok: metric.target_met === true,
        miss: metric.target_met === false,
      }"
      >{{
        metric.target_met == null ? "—" : metric.target_met ? "达标" : "未达标"
      }}</span
    >
  </div>
  <template v-if="routing">
    <div class="facts">
      <div>
        正确 / 测试<b
          >{{ metric.correct_count ?? "—" }} / {{ metric.count ?? "—" }}</b
        >
      </div>
      <div>
        不可达<b>{{ metric.unreachable_count ?? "—" }}</b>
      </div>
      <div>
        P95（毫秒）<b>{{ fmt(total.p95, 3) }}</b>
      </div>
    </div>
    <p class="note">
      {{ metric.nodes ?? "—" }} 个节点 · {{ metric.edges ?? "—" }} 条边。用
      Bellman-Ford 核对 Dijkstra 路径和不可达判定。全部正确且 P95 ≤ 1
      秒时达标，结果仅适用于该路网规模。
    </p>
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>耗时（毫秒）</th>
            <th>平均</th>
            <th>中位数</th>
            <th>P95</th>
            <th>最大</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th>Dijkstra</th>
            <td v-for="k in ['mean', 'p50', 'p95', 'max']" :key="k">
              {{ fmt(total[k], 4) }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </template>
  <template v-else>
    <div class="facts">
      <div>
        平均（毫秒）<b>{{ fmt(total.avg, 3) }}</b>
      </div>
      <div>
        P95（毫秒）<b>{{ fmt(total.p95, 3) }}</b>
      </div>
      <div>
        最大（毫秒）<b>{{ fmt(total.max, 3) }}</b>
      </div>
    </div>
    <p class="note">
      {{ metric.size ?? "—" }} × {{ metric.size ?? "—" }} ·
      {{ metric.repeats ?? "—" }} 轮 · 每轮指派
      {{ metric.offers_per_round ?? "—" }} 单，等待
      {{ metric.waiting_per_round ?? "—" }} 单。全轮最大耗时目标 ≤ 2,000 毫秒。
    </p>
    <div class="chart" v-if="rounds.length">
      <div class="split">
        <b>逐轮耗时（毫秒）</b><small>最高 {{ fmt(maximum, 2) }}</small>
      </div>
      <div class="bars">
        <div
          v-for="(n, i) in rounds"
          :key="i"
          :title="'第 ' + (i + 1) + ' 轮 · ' + fmt(n, 3, ' ms')"
          :class="{ over: n !== null && n > 2000 }"
          :style="{ height: ((n ?? 0) / (maximum || 1)) * 100 + '%' }"
        ></div>
      </div>
      <div class="split">
        <small>第 1 轮</small><small>第 {{ rounds.length }} 轮</small>
      </div>
    </div>
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>阶段（毫秒）</th>
            <th>平均</th>
            <th>P95</th>
            <th>最大</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(label, k) in stages" :key="k">
            <th>{{ label }}</th>
            <td v-for="stat in ['avg', 'p95', 'max']" :key="stat">
              {{ fmt(obj(timing[k])[stat], 3) }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p class="note">
      独立 SQLite {{ metric.sqlite ?? "—" }} 基准 ·
      {{ metric.network ?? "—" }} · 种子
      {{
        metric.seed ?? "—"
      }}。全轮含扫描至事务提交，排除初始化与恢复。此结果不代表线上并发性能。
    </p>
  </template>
</template>
