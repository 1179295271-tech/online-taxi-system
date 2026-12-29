<script setup lang="ts">
import { onUnmounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { Plus } from "@element-plus/icons-vue";
defineProps<{ id: string; label: string; disabled?: boolean }>();
const emit = defineEmits<{ select: [file?: File] }>();
const preview = ref("");
function clearPreview() {
  if (preview.value) URL.revokeObjectURL(preview.value);
  preview.value = "";
}
onUnmounted(clearPreview);
function select(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  clearPreview();
  if (file && file.size > 5 * 1024 * 1024) {
    input.value = "";
    emit("select", undefined);
    ElMessage.error("图片不能超过 5 MiB");
    return;
  }
  if (file) preview.value = URL.createObjectURL(file);
  emit("select", file);
}
</script>
<template>
  <label class="tile" :for="id">
    <input
      :id="id"
      type="file"
      accept="image/jpeg,image/png"
      required
      :disabled="disabled"
      @change="select"
    />
    <img v-if="preview" :src="preview" alt="" /><Plus
      v-else
      aria-hidden="true"
    />
    <span>{{ label }}</span>
  </label>
</template>
<style scoped>
.tile {
  position: relative;
  min-height: 100px;
  border: 1px dashed #9eb8ad;
  border-radius: 10px;
  background: #f7faf8;
  display: grid;
  place-content: center;
  justify-items: center;
  gap: 7px;
  cursor: pointer;
  color: #285747;
  font-size: 0.9rem;
  text-align: center;
}
.tile:focus-within {
  outline: 2px solid #106451;
}
.tile input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}
.tile svg {
  width: 22px;
  height: 22px;
}
.tile img {
  max-width: 90%;
  height: 52px;
  object-fit: contain;
}
</style>
