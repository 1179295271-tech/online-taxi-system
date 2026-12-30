<script setup lang="ts">
import { onMounted } from "vue";
import {
  Refresh,
  ArrowLeft,
  ArrowRight,
  Histogram,
} from "@element-plus/icons-vue";
import { useRuns } from "./experiments/useRuns";
import { kinds, states, stamp } from "./experiments/model";
import NewRun from "./experiments/NewRun.vue";
import RunDetail from "./experiments/RunDetail.vue";
import "./experiments/lab.css";
const {
  history,
  run,
  active,
  kind,
  status,
  listError,
  detailError,
  loading,
  reading,
  select,
  load,
  refresh,
  created,
} = useRuns();
onMounted(() => load());
</script>
<template>
  <div class="lab">
    <div class="split lab-top">
      <div>
        <h1>算法实验</h1>
        <p class="note">
          离线评估结果不计入<RouterLink class="link" to="/admin/reports"
            >运营报表</RouterLink
          >。时间均为北京时间。
        </p>
      </div>
      <div class="actions">
        <button class="lab-btn" :disabled="loading || reading" @click="refresh">
          <Refresh />刷新</button
        ><NewRun @created="created" />
      </div>
    </div>
    <div class="lab-grid">
      <aside class="sheet history">
        <div class="split">
          <h2>实验记录</h2>
          <small v-if="history">共 {{ history.total }} 条</small>
        </div>
        <div class="filters">
          <select v-model="kind" aria-label="筛选实验类型" @change="load()">
            <option value="">全部类型</option>
            <option v-for="(label, k) in kinds" :key="k" :value="k">
              {{ label }}
            </option>
          </select>
          <select v-model="status" aria-label="筛选状态" @change="load()">
            <option value="">全部状态</option>
            <option v-for="(label, k) in states" :key="k" :value="k">
              {{ label }}
            </option>
          </select>
        </div>
        <p v-if="listError" role="alert" class="warning">
          {{ listError }} <button class="link" @click="refresh">重试</button>
        </p>
        <p v-if="loading && !history" class="note">正在获取记录…</p>
        <p v-else-if="history && !history.items.length" class="note">
          暂无匹配记录
        </p>
        <div class="run-list">
          <button
            v-for="row in history?.items"
            :key="row.run_id"
            class="run-link"
            :aria-pressed="row.run_id === active"
            @click="select(row.run_id)"
          >
            <span class="split"
              ><b>#{{ row.run_id }} {{ kinds[row.type] }}</b
              ><span class="pill" :class="row.status">{{
                states[row.status]
              }}</span></span
            >
            <span class="version">{{ row.dataset_version }}</span>
            <small>{{ stamp(row.created_at) }}</small>
          </button>
        </div>
        <div
          class="split pager"
          v-if="history && history.total > history.page_size"
        >
          <button
            class="icon"
            aria-label="上一页"
            :disabled="history.page === 1 || loading"
            @click="load(history.page - 1)"
          >
            <ArrowLeft />
          </button>
          {{ history.page }} /
          {{ Math.ceil(history.total / history.page_size) }}
          <button
            class="icon"
            aria-label="下一页"
            :disabled="
              history.page * history.page_size >= history.total || loading
            "
            @click="load(history.page + 1)"
          >
            <ArrowRight />
          </button>
        </div>
      </aside>
      <div class="sheet detail">
        <p v-if="detailError" class="warning" role="alert">
          {{ detailError }}
          <button class="link" @click="select(active)">
            重新查询 #{{ active }}
          </button>
        </p>
        <RunDetail v-if="run" :key="run.run_id" :run="run" />
        <div v-else-if="!detailError" class="empty">
          <Histogram />
          <h2>
            {{
              reading || loading
                ? "正在读取实验…"
                : kind || status
                  ? "未找到符合条件的实验"
                  : "还没有实验结果"
            }}
          </h2>
          <p class="note" v-if="!reading && !loading && !listError">
            {{
              kind || status
                ? "调整左侧筛选条件，或新建实验。"
                : "点击“新建实验”，选择已登记的数据集开始离线评估。"
            }}
          </p>
        </div>
      </div>
    </div>
  </div>
</template>
