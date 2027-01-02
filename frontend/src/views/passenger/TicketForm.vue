<script setup lang="ts">
import type { Types } from "../../api/http";
import { useTicketForm, ticketNames } from "./ticketForm";
const props = defineProps<{
  orderId: string;
  ticketId?: string;
  inTrip?: boolean;
  paid?: boolean;
  completed?: boolean;
  initialKind?: Types["TicketType"];
}>();
const emit = defineEmits<{ done: [message: string]; refresh: [] }>();
const {
  content,
  kind,
  file,
  busy,
  error,
  length,
  invalidFile,
  valid,
  uncertain,
  submit,
} = useTicketForm(props.orderId, props.ticketId, (m) => emit("done", m));
if (props.initialKind) kind.value = props.initialKind;
function selectFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0];
}
</script>
<template>
  <form @submit.prevent="submit">
    <fieldset :disabled="busy || uncertain">
      <label v-if="!ticketId"
        >工单类型
        <select v-model="kind">
          <option
            v-for="(name, value) in ticketNames"
            :key="value"
            :value="value"
            :disabled="
              (value === 'LOST_ITEM' && !completed) ||
              (value === 'TERMINATE' && !inTrip) ||
              (value === 'REFUND' && !paid)
            "
          >
            {{ name }}
          </option>
        </select>
      </label>
      <small v-if="kind === 'TERMINATE'"
        >提交后需等待平台处理，申请本身不会结束行程。</small
      >
      <small v-if="kind === 'REFUND'"
        >退款申请提交后由平台审核，通过后执行退款；提交申请不会立即扣退资金。</small
      >
      <label
        >{{ ticketId ? "补充说明" : "问题描述" }}
        <textarea
          v-model="content"
          rows="4"
          required
          :placeholder="
            kind === 'LOST_ITEM'
              ? '请描述物品外观、可能遗落的位置，例如：后排右侧的蓝色折伞。'
              : '请描述事情经过及诉求，避免填写身份证号等敏感信息。'
          "
        />
      </label>
      <small :class="{ warn: length > 2000 }">{{ length }}/2000 字</small>
      <label
        >证据图片（选填）<input
          type="file"
          accept="image/png,image/jpeg"
          @change="selectFile"
      /></label>
      <small :class="{ warn: invalidFile }"
        >支持 JPG、PNG，单张不超过 5 MiB。请先遮挡无关个人信息。</small
      >
      <small>订单相关人员可能看到工单文字，证据文件单独鉴权。</small>
      <button
        class="primary"
        type="submit"
        :disabled="!valid || busy || uncertain"
      >
        {{ busy ? "提交中…" : ticketId ? "提交补充" : "提交工单" }}
      </button>
    </fieldset>
    <p v-if="error" role="alert">{{ error }}</p>
    <button
      v-if="uncertain"
      class="link"
      type="button"
      @click="emit('refresh')"
    >
      刷新工单核对
    </button>
    <button
      v-if="uncertain"
      class="link"
      type="button"
      @click="
        uncertain = false;
        error = '';
      "
    >
      已核对，继续编辑
    </button>
  </form>
</template>
<style scoped>
fieldset {
  border: none;
  padding: 0;
  margin: 0;
  min-width: 0;
}
label,
small {
  display: block;
  margin-top: 10px;
}
label {
  font-weight: 600;
}
small {
  color: #536a64;
  margin-top: 4px;
}
select,
textarea,
input {
  width: 100%;
  min-width: 0;
  display: block;
  font: inherit;
  font-size: 14px;
  font-weight: 400;
  background: white;
  border: 1px solid #b4cac2;
  color: inherit;
  border-radius: 9px;
  padding: 9px;
  margin-top: 5px;
  resize: vertical;
}
[role="alert"],
.warn {
  color: #9e3921;
}
.link {
  margin-right: 10px;
}
</style>
