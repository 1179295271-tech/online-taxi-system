<script setup lang="ts">
import { onScopeDispose, ref } from "vue";
import { privateImage, type Types } from "../../api/http";
import { getTicket } from "../../api/passengerServices";
import { ticketNames, statuses } from "./ticketForm";
import { businessTime } from "./trip";
import { useQuery } from "./useQuery";
import TicketForm from "./TicketForm.vue";
const props = defineProps<{ ticket: Types["TicketDTO"] }>();
const emit = defineEmits<{ done: [message: string] }>();
const { load, loading, failed, data, reset } = useQuery(() =>
  getTicket(props.ticket.id),
);
const time = (value: string) => businessTime.format(new Date(value));
const fileError = ref("");
const downloading = ref(false);
let live = true;
onScopeDispose(() => {
  live = false;
  reset();
});
function toggle(e: Event) {
  fileError.value = "";
  if ((e.target as HTMLDetailsElement).open) void load();
  else reset();
}
async function download(id: string) {
  if (downloading.value) return;
  fileError.value = "";
  downloading.value = true;
  try {
    const image = await privateImage(id);
    if (!live || !data.value) return;
    const url = URL.createObjectURL(image);
    const a = document.createElement("a");
    a.href = url;
    a.download =
      "evidence-" + id + (image.type === "image/png" ? ".png" : ".jpg");
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 30000);
  } catch {
    fileError.value = "图片不可用或无权下载。";
  } finally {
    downloading.value = false;
  }
}
</script>
<template>
  <details @toggle="toggle">
    <summary>
      {{ ticketNames[ticket.ticket_type] }} #{{ ticket.id }} ·
      {{ statuses[data?.status ?? ticket.status] }}
      <small>{{ time(ticket.created_at) }} · 订单 #{{ ticket.order_id }}</small>
      <span>{{ ticket.content }}</span>
    </summary>
    <p v-if="failed" role="alert">
      无法加载工单。<button class="link" @click="load">重试</button>
    </p>
    <p v-else-if="loading">正在加载…</p>
    <template v-else-if="data">
      <h3>处理记录</h3>
      <div v-for="item in data.events" :key="item.id" class="event">
        <small
          >{{ time(item.created_at) }} ·
          {{
            {
              CREATED: "已提交",
              COMMENT: "补充说明",
              EVIDENCE: "证据",
              RESOLVED: "处理结果",
            }[item.event_type]
          }}</small
        >
        <div v-if="item.event_type !== 'CREATED'">{{ item.content }}</div>
        <button
          v-if="item.file_id"
          class="link"
          :disabled="downloading"
          @click="download(item.file_id)"
        >
          下载证据图片
        </button>
      </div>
      <p v-if="fileError" role="alert">{{ fileError }}</p>
      <TicketForm
        v-if="data.status !== 'RESOLVED'"
        :ticket-id="data.id"
        :order-id="data.order_id"
        @done="emit('done', $event)"
        @refresh="load"
      />
      <p
        v-else-if="
          data.result && !data.events.some((e) => e.event_type === 'RESOLVED')
        "
      >
        {{ data.result }}
      </p>
    </template>
  </details>
</template>
<style scoped>
details {
  border-top: 1px solid #d8e5df;
  margin-top: 14px;
  padding-top: 14px;
  overflow-wrap: anywhere;
}
summary {
  cursor: pointer;
  color: #106451;
  font-weight: 600;
}
summary span,
small {
  display: block;
  font-weight: 400;
  color: #48635c;
}
summary span,
.event div {
  white-space: pre-wrap;
  color: #183831;
}
.event {
  padding: 6px 0;
  border-left: 3px solid #bbdacb;
  padding-left: 12px;
}
h3 {
  font-size: 15px;
  margin-bottom: 8px;
}
[role="alert"] {
  color: #9e3921;
}
</style>
