<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import { submitIdentity, uploadPrivateFile } from "../../api/auth";
import type { Types } from "../../api/http";
import PrivateImageInput from "../../components/PrivateImageInput.vue";

const props = defineProps<{ driver: boolean }>();
const emit = defineEmits<{ submitted: [review: Types["IdentityReview"]] }>();
type DocType = Types["IdentitySubmission"]["document_type"];
const types: Record<DocType, string> = {
  RESIDENT_ID: "中华人民共和国居民身份证",
  HK_MACAO_PERMIT: "港澳居民来往内地通行证",
  TAIWAN_PERMIT: "台湾居民来往大陆通行证",
  PASSPORT: "护照",
  OTHER: "其他",
};
const kind = ref<DocType | "">("");
const name = ref("");
const number = ref("");
const busy = ref(false);
type Side = "front" | "back" | "portrait" | "driving" | "vehicle";
const purposes = {
  front: "IDENTITY",
  back: "IDENTITY",
  portrait: "PORTRAIT",
  driving: "DRIVING",
  vehicle: "VEHICLE",
} as const;
const images = reactive<Record<Side, { file?: File; id?: string }>>({
  front: {},
  back: {},
  portrait: {},
  driving: {},
  vehicle: {},
});
const slots = computed<Side[]>(() =>
  props.driver
    ? ["front", "back", "portrait", "driving", "vehicle"]
    : ["front", "back"],
);
const titles = computed(() => ({
  front: kind.value === "PASSPORT" ? "护照资料页（正面）" : "证件正面",
  back: kind.value === "PASSPORT" ? "护照背面或相邻页" : "证件反面",
  portrait: "本人正面照片（司机头像）",
  driving: "驾驶证",
  vehicle: "行驶证",
}));
const numberLabel = computed(() =>
  kind.value === "RESIDENT_ID"
    ? "身份证号"
    : kind.value === "PASSPORT"
      ? "护照号码"
      : ["HK_MACAO_PERMIT", "TAIWAN_PERMIT"].includes(kind.value)
        ? "通行证号码"
        : "证件号码",
);
function changeKind() {
  number.value = "";
  images.front = {};
  images.back = {};
}
async function upload(side: Side) {
  const entry = images[side];
  if (!entry.id && entry.file)
    entry.id = (await uploadPrivateFile(entry.file, purposes[side])).file_id;
  return entry.id!;
}
async function submit() {
  if (!kind.value || !name.value.trim() || !number.value.trim() || busy.value)
    return;
  const missing = slots.value.find((side) => !images[side].file);
  if (missing) {
    ElMessage.error("请上传" + titles.value[missing]);
    document.getElementById("doc-" + missing)?.focus();
    return;
  }
  busy.value = true;
  try {
    const reply = await submitIdentity({
      document_type: kind.value,
      real_name: name.value.trim(),
      document_number: number.value.trim(),
      file_id: await upload("front"),
      back_file_id: await upload("back"),
      driving_file_id: props.driver ? await upload("driving") : null,
      vehicle_file_id: props.driver ? await upload("vehicle") : null,
      portrait_file_id: props.driver ? await upload("portrait") : null,
    });
    emit("submitted", reply);
    ElMessage.success("材料已提交，等待人工审核");
  } catch {
    /* Shared HTTP feedback; keep selected files for retry. */
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <form class="identity-form" @submit.prevent="submit">
    <fieldset :disabled="busy">
      <label for="document-type">证件类型</label>
      <select id="document-type" v-model="kind" required @change="changeKind">
        <option value="" disabled>请选择证件类型</option>
        <option v-for="(text, value) in types" :key="value" :value="value">
          {{ text }}
        </option>
      </select>
      <template v-if="kind">
        <label for="real-name">姓名</label>
        <input
          id="real-name"
          v-model.trim="name"
          required
          maxlength="64"
          autocomplete="name"
          minlength="2"
          pattern="\p{Script=Han}{2,64}"
          title="姓名须为至少两个汉字"
          placeholder="请输入证件上的姓名，至少两个汉字"
        />
        <label for="document-number">{{ numberLabel }}</label>
        <input
          id="document-number"
          v-model.trim="number"
          required
          :maxlength="kind === 'RESIDENT_ID' ? 18 : 64"
          :pattern="kind === 'RESIDENT_ID' ? '[0-9]{17}[0-9Xx]' : undefined"
          :title="
            kind === 'RESIDENT_ID' ? '请输入18位身份证号，末位可为X' : undefined
          "
          autocomplete="off"
          :placeholder="'请输入' + numberLabel"
        />
        <div class="materials">
          <PrivateImageInput
            v-for="side in slots"
            :key="side === 'front' || side === 'back' ? kind + side : side"
            :id="'doc-' + side"
            :label="titles[side]"
            :document-file="side !== 'portrait'"
            :disabled="busy"
            @select="(file) => (images[side] = { file })"
          />
        </div>
        <small
          >可拍摄原件或选择相册照片。电子证件支持 JPG、PNG 和 PDF，每份最多 5
          MiB。</small
        >
        <button type="submit" class="confirm" :disabled="busy">
          {{ busy ? "正在提交…" : "提交审核" }}
        </button>
      </template>
    </fieldset>
  </form>
</template>
<style scoped>
fieldset {
  border: 0;
  padding: 0;
  margin: 0;
  min-width: 0;
  display: grid;
  gap: 8px;
}
fieldset > label:not(:first-child) {
  margin-top: 10px;
}
select,
input {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #c8d7d1;
  border-radius: 8px;
  padding: 10px 12px;
  background: white;
  font: inherit;
}
.materials {
  margin-top: 12px;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr));
  gap: 10px;
}
small {
  color: #52685f;
}
.confirm {
  justify-self: start;
  background: #106451;
  color: white;
  border-radius: 8px;
  padding: 10px 19px;
  margin-top: 12px;
}
</style>
