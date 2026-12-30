<script setup lang="ts">
import { ref, shallowRef, onBeforeUnmount } from "vue";
import {
  DocumentChecked,
  Files,
  Close,
  ArrowLeft,
  ArrowRight,
} from "@element-plus/icons-vue";
import { getRun } from "../../../api/experiments";
import type { Types } from "../../../api/http";
import { type Detail, type Json, type Module, describe } from "./model";
import { verify } from "./verify";

const props = defineProps<{
  run: Detail;
  section: Module;
  file: Types["ExperimentArtifact"];
}>();
const dialog = ref<HTMLDialogElement>();
const rows = shallowRef<Json[]>([]);
const pageSize = 10;
const offset = ref(0),
  reading = ref(false),
  readError = ref("");
const progress = ref<number>(),
  problem = ref(""),
  result = shallowRef<ReturnType<typeof verify>>();
let sequence = 0,
  audit = 0;
onBeforeUnmount(() => {
  sequence++;
  audit++;
  dialog.value?.close();
});
async function read(start: number, limit: number) {
  const { file, run } = props;
  const d = await getRun(run.run_id, {
    artifact: file.name,
    offset: start,
    limit,
  });
  // The server verifies the file digest before returning each page. Also pin
  // pages to the exact report selected in this view.
  if (
    d.run_id !== run.run_id ||
    d.artifact !== file.name ||
    d.offset !== start ||
    d.total_rows !== file.rows ||
    d.artifacts.find((a) => a.name === file.name)?.sha256 !== file.sha256 ||
    d.rows?.length !== Math.min(limit, d.total_rows - start)
  )
    throw new Error("产物版本或行数发生变化，请刷新实验后重试。");
  return d.rows;
}
function failure(e: unknown) {
  return e instanceof Error && e.name === "Error" ? e.message : describe(e);
}
async function show(start = 0) {
  const token = ++sequence;
  if (!dialog.value?.open) dialog.value?.showModal();
  reading.value = true;
  offset.value = start;
  rows.value = [];
  readError.value = "";
  try {
    const data = await read(start, pageSize);
    if (token === sequence) rows.value = data;
  } catch (e) {
    if (token === sequence) readError.value = failure(e);
  } finally {
    if (token === sequence) reading.value = false;
  }
}
async function check() {
  const token = ++audit;
  const all: Json[] = [];
  result.value = undefined;
  progress.value = 0;
  problem.value = "";
  try {
    while (all.length < (props.file.rows ?? 0)) {
      const page = await read(all.length, 500);
      if (token !== audit) return;
      all.push(...page);
      progress.value = all.length;
    }
    result.value = verify(props.run, props.section, all);
  } catch (e) {
    if (token === audit) problem.value = failure(e);
  } finally {
    if (token === audit) progress.value = undefined;
  }
}
function cancel() {
  audit++;
  progress.value = undefined;
}
</script>
<template>
  <div class="evidence">
    <div class="split">
      <div>
        <b>原始结果</b>
        <div class="note">{{ file.name }} · {{ file.rows }} 行</div>
      </div>
      <div class="actions">
        <button class="lab-btn" @click="show()"><Files />查看原始记录</button>
        <button
          v-if="progress === undefined"
          class="lab-btn solid"
          @click="check"
        >
          <DocumentChecked />核验统计
        </button>
        <button v-else class="lab-btn" @click="cancel">
          停止核验 {{ progress }} / {{ file.rows }}
        </button>
      </div>
    </div>
    <p v-if="problem" role="alert" class="warning">{{ problem }}</p>
    <div v-if="result" role="status">
      <p v-if="!result.differences.length" class="success">
        核验一致 · 已读取 {{ file.rows }} 行，{{ result.checked }}
        项统计检查通过。
      </p>
      <details v-else open class="warning">
        <summary>发现 {{ result.differences.length }} 项差异</summary>
        <p v-for="item in result.differences" :key="item">{{ item }}</p>
      </details>
    </div>
  </div>
  <dialog
    class="raw"
    ref="dialog"
    aria-labelledby="raw-title"
    @close="sequence++"
  >
    <div class="split">
      <h2 id="raw-title">原始记录 · #{{ run.run_id }}</h2>
      <button class="icon" aria-label="关闭" @click="dialog?.close()">
        <Close />
      </button>
    </div>
    <p class="note">
      {{ file.name }} · {{ file.bytes }} 字节<br />SHA-256 {{ file.sha256 }}
    </p>
    <div class="split pager">
      <button
        aria-label="上一页记录"
        class="icon"
        :disabled="reading || !offset"
        @click="show(offset - pageSize)"
      >
        <ArrowLeft />
      </button>
      <span
        >第 {{ file.rows ? offset + 1 : 0 }}–{{
          Math.min(offset + pageSize, file.rows ?? 0)
        }}
        行，共 {{ file.rows }} 行</span
      >
      <button
        aria-label="下一页记录"
        class="icon"
        :disabled="reading || offset + pageSize >= (file.rows ?? 0)"
        @click="show(offset + pageSize)"
      >
        <ArrowRight />
      </button>
    </div>
    <p v-if="readError" role="alert" class="warning">
      {{ readError }} <button class="link" @click="show(offset)">重试</button>
    </p>
    <p v-else-if="reading">正在读取…</p>
    <p v-else-if="!rows.length">没有可显示的记录。</p>
    <div class="raw-body" v-else>
      <details
        v-for="(row, index) in rows"
        :key="offset + index"
        :open="index === 0"
      >
        <summary>
          第 {{ offset + index + 1 }} 行 ·
          {{
            row.trajectory_id ??
            row.strategy ??
            (row.round ? "全轮耗时" : "路径样本")
          }}
          {{ row.order_id ? " / 订单 " + row.order_id : "" }}
        </summary>
        <pre>{{ JSON.stringify(row, null, 2) }}</pre>
      </details>
    </div>
  </dialog>
</template>
