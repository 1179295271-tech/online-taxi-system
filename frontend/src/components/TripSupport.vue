<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue";
import type { Types } from "../api/http";
import { messages, sendMessage } from "../api/experience";
import TicketForm from "../views/passenger/TicketForm.vue";
import { useAuth } from "../stores/auth";
const props = defineProps<{ order: Types["OrderDTO"] }>();
const auth = useAuth();
const storageKey = () => `trip-message:${auth.user?.id}:${props.order.id}`;
const rows = ref<Types["MessageDTO"][]>([]),
  text = ref(""),
  error = ref(""),
  syncError = ref(""),
  busy = ref(false),
  showTicket = ref(false),
  notice = ref("");
let timer: ReturnType<typeof setTimeout>,
  alive = true,
  generation = 0;
let loading = false;
const pending = ref<{ content: string; key: string }>();
function restorePending() {
  try {
    const value = JSON.parse(sessionStorage.getItem(storageKey()) ?? "null");
    pending.value =
      value &&
      typeof value.content === "string" &&
      typeof value.key === "string"
        ? value
        : undefined;
    if (pending.value) {
      text.value = pending.value.content;
      error.value = "有一条结果未确认的消息，点击重试核实原结果。";
    }
  } catch {
    pending.value = undefined;
  }
}
async function load() {
  clearTimeout(timer);
  if (document.hidden || loading) return;
  loading = true;
  const current = generation,
    id = props.order.id;
  try {
    const incoming = await messages(id, rows.value.at(-1)?.id ?? "0");
    if (alive && current === generation) {
      syncError.value = "";
      const ids = new Set(rows.value.map((x) => x.id));
      rows.value.push(...incoming.filter((x) => !ids.has(x.id)));
    }
  } catch {
    if (alive && current === generation)
      syncError.value = "消息暂未同步，可稍后重试";
  } finally {
    loading = false;
    if (alive && !document.hidden)
      timer = setTimeout(() => void load(), current !== generation ? 0 : 3000);
  }
}
async function send() {
  if (busy.value || (!pending.value && !text.value.trim())) return;
  const current = generation,
    id = props.order.id,
    key = storageKey();
  pending.value ??= { content: text.value.trim(), key: crypto.randomUUID() };
  try {
    sessionStorage.setItem(key, JSON.stringify(pending.value));
  } catch {
    /* Memory retry remains available when storage is blocked. */
  }
  busy.value = true;
  error.value = "";
  try {
    await sendMessage(id, pending.value.content, pending.value.key);
    try {
      sessionStorage.removeItem(key);
    } catch {
      /* Server idempotency still protects replay. */
    }
    if (!alive || current !== generation) return;
    pending.value = undefined;
    text.value = "";
    await load();
  } catch (failure) {
    if (!alive || current !== generation) return;
    const detail = (
      failure as {
        response?: { data?: { error?: { code?: string; message?: string } } };
      }
    ).response?.data?.error;
    if (detail?.code === "STATE_CONFLICT") {
      try {
        sessionStorage.removeItem(key);
      } catch {
        /* Original server result is definitive. */
      }
      pending.value = undefined;
      error.value = detail.message || "行程已经结束，消息未发送";
    } else error.value = "发送结果未确认，点击重试会使用原请求，不重复发送。";
  } finally {
    busy.value = false;
  }
}
watch(
  () => props.order.id,
  () => {
    generation++;
    rows.value = [];
    pending.value = undefined;
    text.value = "";
    restorePending();
    void load();
  },
);
onMounted(() => {
  document.addEventListener("visibilitychange", visible);
  restorePending();
  void load();
});
onUnmounted(() => {
  document.removeEventListener("visibilitychange", visible);
  alive = false;
  generation++;
  clearTimeout(timer);
});
function visible() {
  if (!document.hidden) void load();
  else clearTimeout(timer);
}
</script>
<template>
  <section class="trip-support">
    <h3>司乘联系与行程帮助</h3>
    <small
      >站内消息约3秒同步，行程结束后只读。请勿发送证件号、支付密码；司机请停车后回复。</small
    >
    <ul aria-label="司乘消息">
      <li v-for="m in rows" :key="m.id" :class="{ mine: m.mine }">
        <b>{{ m.mine ? "我" : m.sender === "DRIVER" ? "司机" : "乘客" }}</b>
        {{ m.content }}
        <small>{{ new Date(m.created_at).toLocaleTimeString("zh-CN") }}</small>
      </li>
    </ul>
    <p v-if="!rows.length">暂无消息</p>
    <form
      v-if="
        pending ||
        (order.driver &&
          ['ACCEPTED', 'ARRIVED', 'IN_TRIP'].includes(order.status))
      "
      @submit.prevent="send"
    >
      <input
        v-model="text"
        aria-label="发送司乘消息"
        maxlength="500"
        :disabled="busy || !!pending"
        placeholder="例如：请在东门等候"
      />
      <button :disabled="busy || (!pending && !text.trim())">
        {{ busy ? "发送中…" : pending ? "重试原消息" : "发送" }}
      </button>
    </form>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="syncError" role="status">{{ syncError }}</p>
    <button @click="showTicket = !showTicket">
      {{ showTicket ? "收起问题反馈" : "联系平台 / 爽约 / 异常行程" }}
    </button>
    <p role="status">{{ notice }}</p>
    <TicketForm
      v-if="showTicket"
      :key="order.id"
      :order-id="order.id"
      :in-trip="order.status === 'IN_TRIP'"
      :paid="order.status === 'COMPLETED'"
      @done="
        notice = $event;
        showTicket = false;
      "
    />
    <details>
      <summary>紧急帮助</summary>
      <p>如遇人身危险，请直接拨打当地报警电话；平台工单不是即时报警服务。</p>
      <a href="tel:110">拨打110</a
      ><RouterLink to="/profile">查看本人账户资料</RouterLink>
    </details>
  </section>
</template>
<style scoped>
.trip-support {
  border: 1px solid #e1e7e3;
  border-radius: 12px;
  padding: 14px;
  margin: 14px 0;
}
ul {
  max-height: 230px;
  overflow: auto;
  list-style: none;
  padding: 0;
}
li {
  padding: 9px;
  margin: 6px 0;
  background: #f3f5f4;
  border-radius: 8px;
  overflow-wrap: anywhere;
}
li.mine {
  background: #edf7ef;
}
small {
  display: block;
  font-size: 11px;
  color: #7a8580;
}
form {
  display: flex;
  gap: 8px;
}
input {
  min-width: 0;
  flex: 1;
}
details {
  margin-top: 14px;
}
a {
  display: inline-block;
  margin-right: 12px;
}
button {
  color: #176e57;
  padding: 8px;
}
p {
  font-size: 13px;
}
</style>
