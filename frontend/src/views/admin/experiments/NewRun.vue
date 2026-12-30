<script setup lang="ts">
import { ref, reactive } from "vue";
import { Close, Plus } from "@element-plus/icons-vue";
import { useAuth } from "../../../stores/auth";
import { buildRequest, kinds, defaults } from "./model";
import { useSubmission } from "./useRuns";
const emit = defineEmits<{ created: [id: string] }>();
const dialog = ref<HTMLDialogElement>();
const { busy, error, submit, pending } = useSubmission(
  useAuth().user!.id,
  sessionStorage,
);
const form = reactive(defaults());
const prior = pending.value?.body;
if (prior?.config)
  Object.assign(form, {
    type: prior.type,
    dataset_version: prior.dataset_version,
    size: prior.config.size,
    performance_size: prior.config.performance_size,
    route_samples: prior.config.route_samples,
    seedText: prior.config.seeds?.join(", ") ?? form.seedText,
  });
async function send() {
  if (busy.value) return;
  try {
    const id = await submit(pending.value?.body ?? buildRequest(form));
    if (id) {
      dialog.value?.close();
      emit("created", id);
    }
  } catch (e) {
    error.value = (e as Error).message;
  }
}
</script>
<template>
  <button class="lab-btn solid" @click="dialog?.showModal()">
    <Plus />{{ pending ? "确认提交结果" : "新建实验" }}
  </button>
  <dialog
    ref="dialog"
    class="create-run"
    aria-labelledby="create-title"
    @cancel="busy && $event.preventDefault()"
  >
    <div class="split">
      <h2 id="create-title">{{ pending ? "确认原实验请求" : "新建实验" }}</h2>
      <button
        :disabled="busy"
        class="icon"
        aria-label="关闭"
        @click="dialog?.close()"
      >
        <Close />
      </button>
    </div>
    <p class="note">
      登记后由后台异步运行。仅使用已登记的离线数据，不会发起真实派单。
    </p>
    <form @submit.prevent="send">
      <fieldset :disabled="busy || !!pending">
        <label
          >实验类型<select v-model="form.type">
            <option v-for="(name, k) in kinds" :key="k" :value="k">
              {{ name }}
            </option>
          </select></label
        >
        <label
          >数据集版本<input
            v-model="form.dataset_version"
            maxlength="64"
            required
        /></label>
        <label class="wide"
          >随机种子（10–30 个，用逗号分隔）<input
            v-model="form.seedText"
            required
        /></label>
        <label
          >每批订单数<input
            v-model.number="form.size"
            type="number"
            min="2"
            max="200"
            required
        /></label>
        <label
          >路径样本数<input
            v-model.number="form.route_samples"
            type="number"
            min="100"
            max="1000"
            required
        /></label>
        <label
          >性能规模（订单数与司机数）<input
            v-model.number="form.performance_size"
            type="number"
            min="2"
            max="200"
            required
        /></label>
        <label>性能重复次数<input value="30" disabled /></label>
      </fieldset>
      <small
        >单项实验只使用对应参数。ETA 误差和综合实验需要已登记的模型。</small
      >
      <p v-if="error" role="alert" class="warning">{{ error }}</p>
      <p v-if="pending && !busy" class="warning">
        上次请求的结果未知。请用原参数和请求键重试，避免重复登记。
      </p>
      <div class="actions end">
        <button
          type="button"
          class="lab-btn"
          :disabled="busy"
          @click="dialog?.close()"
        >
          取消</button
        ><button class="lab-btn solid" :disabled="busy">
          {{ busy ? "提交中…" : pending ? "重试原请求" : "启动实验" }}
        </button>
      </div>
    </form>
  </dialog>
</template>
