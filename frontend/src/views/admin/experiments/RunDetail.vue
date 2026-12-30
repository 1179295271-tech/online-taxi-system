<script setup lang="ts">
import { computed, ref } from "vue";
import { Clock, Warning } from "@element-plus/icons-vue";
import {
  type Detail,
  type Module,
  modules,
  kinds,
  states,
  isActive,
  stamp,
  obj,
} from "./model";
import Comparison from "./Comparison.vue";
import Performance from "./Performance.vue";
import Evidence from "./Evidence.vue";

const props = defineProps<{ run: Detail }>();
const tabs = computed(() =>
  (Object.keys(modules) as Module[]).filter(
    (k) => Object.keys(obj(props.run.metrics?.[k])).length,
  ),
);
const chosen = ref<Module>();
const current = computed(() =>
  chosen.value && tabs.value.includes(chosen.value)
    ? chosen.value
    : tabs.value[0],
);
const metric = computed(() => obj(props.run.metrics?.[current.value]));
const file = computed(() =>
  props.run.artifacts.find((x) => x.name === modules[current.value]?.file),
);
const versionLabels: Record<string, string> = {
  network_version: "路网版本",
  network_sha256: "路网摘要",
  synthetic: "模拟路网",
  model_version: "模型版本",
  model_manifest_sha256: "模型清单摘要",
  dispatch_algorithm: "派单算法",
  baseline_algorithm: "基准算法",
  dispatch_simulator: "派单模拟器",
  weight_version: "权重版本",
  business_clock: "业务时钟",
  model_clock_policy: "模型时钟策略",
  evaluator: "评估器",
  code_revision: "代码提交",
  code_sha256: "源码摘要",
  platform: "运行平台",
  python: "Python",
};
</script>
<template>
  <div class="split">
    <div class="actions">
      <h2 class="run-title">
        {{ kinds[run.type] }} <span>#{{ run.run_id }}</span>
      </h2>
      <span :class="['pill', run.status]">{{ states[run.status] }}</span>
    </div>
    <span class="pill demo">{{
      run.versions.synthetic === true ? "模拟数据" : "离线评估"
    }}</span>
  </div>
  <div class="meta">
    <span
      >数据集 <b>{{ run.dataset_version }}</b></span
    >
    <span
      >路网 <b>{{ run.versions.network_version ?? "—" }}</b></span
    >
    <span>创建于 {{ stamp(run.created_at) }}</span>
  </div>
  <details class="config">
    <summary>
      配置、版本与产物 <span>{{ run.artifacts.length }} 个文件</span>
    </summary>
    <dl>
      <dt>启动 / 结束</dt>
      <dd>{{ stamp(run.started_at) }} / {{ stamp(run.ended_at) }}</dd>
      <dt>随机种子</dt>
      <dd>{{ run.config.seeds?.join("、") || "—" }}</dd>
      <dt>样本配置</dt>
      <dd>
        派单每批 {{ run.config.size }} 单，路径
        {{ run.config.route_samples }} 组，性能规模
        {{ run.config.performance_size }} ×
        {{ run.config.performance_size }}，重复
        {{ run.config.performance_repeats }} 轮
      </dd>
      <template v-for="(value, k) in run.versions" :key="k">
        <dt>{{ versionLabels[k] ?? k }}</dt>
        <dd>
          <pre v-if="value && typeof value === 'object'">{{
            JSON.stringify(value, null, 2)
          }}</pre>
          <template v-else>{{
            typeof value === "boolean" ? (value ? "是" : "否") : (value ?? "—")
          }}</template>
        </dd>
      </template>
      <template v-for="a in run.artifacts" :key="a.name"
        ><dt>{{ a.name }}</dt>
        <dd>
          {{ a.rows == null ? "汇总报告" : a.rows + " 行" }} ·
          {{ a.bytes }} 字节<br />SHA-256 {{ a.sha256 }}
        </dd></template
      >
    </dl>
  </details>
  <div class="empty" role="status" v-if="isActive(run.status)">
    <Clock />
    <h3>
      {{ run.status === "CREATED" ? "已登记，等待后台执行" : "正在运行实验" }}
    </h3>
    <p class="note">每 3 秒查询一次。关闭页面不会中断任务。</p>
    <p class="note" v-if="run.status === 'CREATED'">
      若长时间排队，请确认实验 worker 已启动。
    </p>
  </div>
  <div v-else-if="run.status === 'FAILED'" class="empty failure" role="alert">
    <Warning />
    <h3>
      {{
        run.failure_code === "WORKER_INTERRUPTED"
          ? "后台执行中断"
          : "实验执行失败"
      }}
    </h3>
    <code>{{ run.failure_code ?? "未提供失败码" }}</code>
    <p>请核对登记版本和后台日志。修复后新建实验，原记录会保留。</p>
  </div>
  <div v-else-if="current">
    <div class="tabs" aria-label="结果分类">
      <button
        v-for="k in tabs"
        :key="k"
        :aria-pressed="current === k"
        @click="chosen = k"
      >
        {{ modules[k].label }}
      </button>
    </div>
    <Comparison
      v-if="current === 'dispatch' || current === 'eta'"
      :key="current"
      :section="current"
      :metric="metric"
      :versions="run.versions"
    />
    <Performance v-else :key="current" :section="current" :metric="metric" />
    <Evidence
      v-if="file && file.rows != null"
      :key="current + file.sha256"
      :run="run"
      :section="current"
      :file="file"
    />
    <p v-else class="note">没有可查询的逐行产物，无法核验。</p>
    <details class="source">
      <summary>查看本项指标 JSON</summary>
      <pre>{{ JSON.stringify(metric, null, 2) }}</pre>
    </details>
  </div>
  <p v-else class="note">本次运行没有可展示的指标。请检查实验产物和版本。</p>
</template>
