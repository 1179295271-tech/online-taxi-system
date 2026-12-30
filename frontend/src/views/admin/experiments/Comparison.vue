<script setup lang="ts">
import { computed, ref } from "vue";
import {
  type Json,
  fmt,
  pct,
  num,
  obj,
  scenes,
  segments,
  models,
} from "./model";
const props = defineProps<{
  section: "dispatch" | "eta";
  metric: Json;
  versions: Json;
}>();
const dispatch = props.section === "dispatch";
const options = dispatch
  ? ["接单等待（秒）", "接单成功率（%）", "空驶率（%）", "接驾等待（秒）"]
  : ["MAE（分钟）", "MAPE（%）"];
const choice = ref(0);
const groups = computed(() => {
  const metrics = obj(
    dispatch ? props.metric.scenarios : props.metric.segments,
  );
  const labels = dispatch ? scenes : segments;
  const methods = dispatch
    ? [
        [String(props.versions.baseline_algorithm), "就近贪心"],
        [String(props.versions.dispatch_algorithm), "加权匈牙利"],
      ]
    : Object.entries(models);
  return Object.entries(labels).map(([key, name]) => {
    const data = obj(metrics[key]);
    const values = dispatch ? obj(data.strategies) : data;
    const series = methods.map(([id, label]) => {
      const row = obj(values[id]);
      const wait = obj(row.accept_wait_s),
        pickup = obj(row.pickup_wait_s);
      const v = dispatch
        ? [wait.mean, row.success_rate, row.empty_mileage_ratio, pickup.mean][
            choice.value
          ]
        : [row.mae_minutes, row.mape_percent][choice.value];
      const ratio = dispatch && [1, 2].includes(choice.value);
      const n = num(v);
      return {
        id,
        label,
        row,
        wait,
        pickup,
        value: n === null ? null : n * (ratio ? 100 : 1),
      };
    });
    return { key, name, data, series };
  });
});
const max = computed(() =>
  dispatch && [1, 2].includes(choice.value)
    ? 100
    : Math.max(
        0.001,
        ...groups.value.flatMap((g) => g.series.map((s) => s.value ?? 0)),
      ),
);
const counts = computed(() => obj(obj(props.metric.dataset).counts));
</script>
<template>
  <div class="split chart-heading">
    <h3>{{ dispatch ? "策略对比" : "预测误差对比" }}</h3>
    <select v-model="choice" aria-label="图表指标">
      <option v-for="(name, i) in options" :key="name" :value="i">
        {{ name }}
      </option>
    </select>
  </div>
  <div class="chart">
    <div class="legend">
      <span v-for="s in groups[0].series" :key="s.id">{{ s.label }}</span>
    </div>
    <div class="compare" v-for="g in groups" :key="g.key">
      <b>{{ g.name }}</b>
      <div class="tracks">
        <div
          v-for="s in g.series"
          :key="s.id"
          class="track"
          :aria-label="g.name + ' ' + s.label + ' ' + fmt(s.value)"
        >
          <div>
            <i
              v-if="s.value !== null"
              :style="{ width: Math.min(100, (s.value / max) * 100) + '%' }"
            ></i>
          </div>
          <span>{{ fmt(s.value) }}</span>
        </div>
      </div>
    </div>
  </div>
  <template v-if="dispatch">
    <p class="note">
      等待仅统计已接单订单，成功率以全部请求为分母。等待降低率为负表示等得更久。接单率下降用百分点表示。
    </p>
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>场景</th>
            <th>等待降低率</th>
            <th>接单率下降</th>
            <th>阈值判断</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="g in groups" :key="g.key">
            <th>{{ g.name }}</th>
            <td>{{ pct(g.data.wait_reduction_fraction) }}</td>
            <td>{{ fmt(g.data.success_rate_drop_pp, 2, " 个百分点") }}</td>
            <td>
              <span
                class="pill"
                :class="{
                  ok: g.data.target_met === true,
                  miss: g.data.target_met === false,
                }"
                >{{
                  g.data.target_met == null
                    ? "—"
                    : g.data.target_met
                      ? "达标"
                      : "未达标"
                }}</span
              >
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <small
      >阈值为等待降低至少 5%，接单率下降不超过 2
      个百分点。项目目标针对均衡场景，其他场景作对照。</small
    >
    <h3>分场景统计</h3>
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>场景 / 策略</th>
            <th>接单 / 请求</th>
            <th>等待均值</th>
            <th>等待 P95</th>
            <th>未接单率</th>
            <th>空驶率</th>
          </tr>
        </thead>
        <tbody v-for="g in groups" :key="g.key">
          <tr v-for="s in g.series" :key="s.id">
            <th>{{ g.name }} · {{ s.label }}</th>
            <td>{{ s.row.accepted ?? "—" }} / {{ s.row.orders ?? "—" }}</td>
            <td>{{ fmt(s.wait.mean, 2, " s") }}</td>
            <td>{{ fmt(s.wait.p95, 2, " s") }}</td>
            <td>{{ pct(s.row.unaccepted_fraction) }}</td>
            <td>{{ pct(s.row.empty_mileage_ratio) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <small
      >空驶率为接驾里程占接驾与载客总里程的比例。每种子结果、未匹配原因和按 300
      秒截尾的等待统计见指标 JSON。</small
    >
  </template>
  <template v-else>
    <p class="note">
      独立测试集 {{ metric.test_count ?? "—" }} 条 · 训练
      {{ counts.train ?? "—" }} / 验证 {{ counts.validation ?? "—" }} / 测试
      {{ counts.test ?? "—" }}<br />模型版本 {{ metric.model_version ?? "—" }}
    </p>
    <div v-for="g in groups" :key="g.key">
      <div class="split chart-heading">
        <h3>{{ g.name }} · {{ g.series[1].row.count ?? "—" }} 条</h3>
        <span
          class="pill"
          :class="{
            ok: g.data.target_met === true,
            miss: g.data.target_met === false,
          }"
          >{{
            g.data.target_met == null
              ? "—"
              : g.data.target_met
                ? "达标"
                : "未达标"
          }}</span
        >
      </div>
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>预测方法</th>
              <th>MAE（分）</th>
              <th>MAPE</th>
              <th>正标签</th>
              <th>零标签</th>
              <th>预测失败</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="s in g.series" :key="s.id">
              <th>{{ s.label }}</th>
              <td>{{ fmt(s.row.mae_minutes, 3) }}</td>
              <td>{{ fmt(s.row.mape_percent, 2, "%") }}</td>
              <td>{{ s.row.positive_label_count ?? "—" }}</td>
              <td>{{ s.row.zero_label_count ?? "—" }}</td>
              <td>{{ s.row.failure_count ?? "—" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <small
        >回退 {{ g.data.fallback_count ?? "—" }} 次 · 预测耗时 P95
        {{ fmt(obj(g.data.latency_ms).p95, 3, " ms") }} · 随机森林 MAE
        {{
          g.data.mae_improves_baseline == null
            ? "—"
            : g.data.mae_improves_baseline
              ? "优于历史均速"
              : "未优于历史均速"
        }}</small
      >
    </div>
    <p class="note">
      随机森林无失败且 MAE ≤ 3 分钟、MAPE ≤ 20% 时达标。MAPE
      仅使用正标签的有效预测。含回退预测会在模型失败时使用历史均速。
    </p>
  </template>
</template>
