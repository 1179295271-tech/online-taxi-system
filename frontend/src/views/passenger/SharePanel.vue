<script setup lang="ts">
import { onScopeDispose, ref, shallowRef } from "vue";
import {
  activeShares,
  createShare,
  revokeShare,
} from "../../api/passengerServices";
import type { Types } from "../../api/http";
import { businessTime } from "./trip";
import { orderFailure, requestKey } from "./orderCommand";
import { useQuery } from "./useQuery";

const props = defineProps<{ orderId: string }>();
const page = ref(1);
const latest = shallowRef<Types["ShareLink"]>();
const busy = ref(false);
const retry = ref("");
const error = ref("");
const note = ref("");
const input = ref<HTMLInputElement>();
const { data, loading, failed, load, reset } = useQuery(() =>
  activeShares(props.orderId, page.value),
);
let live = true;
onScopeDispose(() => {
  live = false;
  reset();
});
const time = (value: string) => businessTime.format(new Date(value));
const origin = window.location.origin;
async function refresh(target = 1) {
  page.value = target;
  await load();
  if (
    data.value &&
    target === 1 &&
    !data.value.items.some((row) => row.share_id === latest.value?.share_id)
  )
    latest.value = undefined;
}
function toggle(event: Event) {
  if ((event.target as HTMLDetailsElement).open) void refresh();
}
async function create() {
  if (busy.value || loading.value) return;
  busy.value = true;
  error.value = note.value = "";
  const key = retry.value || requestKey();
  try {
    const result = await createShare(props.orderId, key);
    if (!live) return;
    latest.value = result;
    retry.value = "";
    await refresh();
  } catch (e) {
    const { uncertain, detail } = orderFailure(e);
    retry.value = uncertain ? key : "";
    error.value = uncertain
      ? "创建结果未确认，请重试原请求。"
      : detail?.message || "未能创建分享。";
  } finally {
    busy.value = false;
  }
}
async function revoke(id: string) {
  if (busy.value || loading.value) return;
  busy.value = true;
  error.value = note.value = "";
  try {
    await revokeShare(props.orderId, id);
    if (!live) return;
    if (latest.value?.share_id === id) latest.value = undefined;
    note.value = "链接已撤销。";
  } catch (e) {
    error.value =
      orderFailure(e).detail?.message || "撤销结果未确认，请核对有效分享。";
  } finally {
    if (live) await refresh();
    busy.value = false;
  }
}
async function copy() {
  if (!input.value) return;
  try {
    await navigator.clipboard.writeText(input.value.value);
    note.value = "已复制分享链接。";
  } catch {
    input.value?.select();
    note.value = "请手动复制上方链接。";
  }
}
</script>
<template>
  <details @toggle="toggle">
    <summary>分享行程</summary>
    <p>
      链接 24 小时内有效。持有链接的人可查看行程状态和时间，请只发给信任的人。
    </p>
    <button class="link" :disabled="busy || loading" @click="create">
      {{ retry ? "重试原分享请求" : "生成分享链接" }}
    </button>
    <div v-if="latest" class="copy">
      <input
        readonly
        ref="input"
        aria-label="行程分享链接"
        :value="origin + latest.url"
        @focus="input?.select()"
      />
      <button class="link" @click="copy">复制链接</button>
    </div>
    <small v-if="error" role="alert">{{ error }}</small>
    <small v-if="note" role="status">{{ note }}</small>
    <div class="row">
      <b>有效分享{{ data ? " · " + data.total : "" }}</b>
      <button class="link" @click="refresh()" :disabled="busy || loading">
        刷新列表
      </button>
    </div>
    <small v-if="loading">正在查询…</small>
    <small v-else-if="failed" role="alert">列表加载失败，请刷新列表。</small>
    <template v-else-if="data">
      <small v-if="!data.total">暂无有效链接</small>
      <div v-for="item in data.items" :key="item.share_id" class="row">
        <span
          >{{
            latest?.share_id === item.share_id
              ? "本次生成"
              : "分享 #" + item.share_id
          }}
          <small>{{ time(item.expires_at) }} 到期</small></span
        >
        <button class="link" :disabled="busy" @click="revoke(item.share_id)">
          撤销分享
        </button>
      </div>
      <div v-if="data.total > data.page_size" class="row">
        <button
          class="link"
          :disabled="page <= 1 || busy"
          @click="refresh(page - 1)"
        >
          上一页
        </button>
        <button
          class="link"
          :disabled="page * data.page_size >= data.total || busy"
          @click="refresh(page + 1)"
        >
          下一页
        </button>
      </div>
    </template>
  </details>
</template>
<style scoped>
details {
  margin: 16px 0 8px;
  padding: 12px 14px;
  border-radius: 12px;
  background: #eff7f3;
  font-size: 14px;
}
summary {
  font-weight: 600;
  cursor: pointer;
  color: #106451;
}
.row,
.copy {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 10px;
  margin: 12px 0 4px;
}
.copy input {
  flex: 1 1 135px;
  min-width: 0;
  width: 100%;
  padding: 8px;
  border: 1px solid #b4cac2;
  background: white;
  border-radius: 7px;
}
small {
  display: block;
  color: #536a64;
}
[role="alert"] {
  color: #9e3921;
}
</style>
