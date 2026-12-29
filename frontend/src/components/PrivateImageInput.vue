<script setup lang="ts">
import { onUnmounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { Document, Plus } from "@element-plus/icons-vue";
const props = defineProps<{
  id: string;
  label: string;
  documentFile?: boolean;
  disabled?: boolean;
}>();
const emit = defineEmits<{ select: [file: File] }>();
const preview = ref("");
const filename = ref("");
function revoke() {
  if (preview.value) URL.revokeObjectURL(preview.value);
  preview.value = "";
}
onUnmounted(revoke);
function select(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  const pdf =
    props.documentFile &&
    (file.type === "application/pdf" ||
      (!file.type && /\.pdf$/i.test(file.name)));
  if (!pdf && !["image/jpeg", "image/png"].includes(file.type)) {
    ElMessage.error(
      props.documentFile
        ? "请选择 JPG、PNG 或 PDF 文件"
        : "请选择 JPG 或 PNG 照片",
    );
    return;
  }
  if (file.size > 5 * 1024 * 1024) {
    ElMessage.error("每份材料最多 5 MiB");
    return;
  }
  revoke();
  if (!pdf) preview.value = URL.createObjectURL(file);
  filename.value = file.name;
  emit("select", file);
}
</script>
<template>
  <div class="tile" role="group" :aria-label="label">
    <img v-if="preview" :src="preview" :alt="label + '预览'" />
    <Document v-else-if="filename" aria-hidden="true" /><Plus
      v-else
      aria-hidden="true"
    />
    <strong>{{ label }}</strong>
    <small v-if="filename">{{ filename }}</small>
    <div class="sources">
      <label
        >拍摄原件<input
          type="file"
          :aria-label="'拍摄' + label"
          accept="image/jpeg,image/png"
          capture="environment"
          :disabled="disabled"
          @change="select"
      /></label>
      <label
        >{{ documentFile ? "照片或电子件" : "选择照片"
        }}<input
          :id="id"
          type="file"
          :aria-label="'选择' + label"
          :accept="
            documentFile
              ? 'image/jpeg,image/png,application/pdf,.pdf'
              : 'image/jpeg,image/png'
          "
          :disabled="disabled"
          @change="select"
      /></label>
    </div>
  </div>
</template>
<style scoped>
.tile {
  min-width: 0;
  border: 1px dashed #9eb8ad;
  border-radius: 10px;
  background: #f7faf8;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 7px;
  padding: 14px 8px;
  color: #285747;
  text-align: center;
}
strong {
  font-size: 0.9rem;
  font-weight: 550;
}
small {
  overflow-wrap: anywhere;
  max-width: 100%;
}
.tile img {
  width: 90%;
  height: 52px;
  object-fit: contain;
}
.tile svg {
  width: 24px;
  height: 24px;
}
.sources {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 6px;
}
.sources label {
  position: relative;
  cursor: pointer;
  border: 1px solid #c2d6cb;
  border-radius: 6px;
  background: white;
  padding: 4px 7px;
  font-size: 0.8rem;
}
.sources label:focus-within {
  outline: 2px solid #106451;
}
.sources input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}
</style>
