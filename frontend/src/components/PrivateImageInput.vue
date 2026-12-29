<script setup lang="ts">
import { ElMessage } from "element-plus";

defineProps<{ id: string; label: string; disabled?: boolean }>();
const emit = defineEmits<{ select: [file?: File] }>();

function select(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (file && file.size > 5 * 1024 * 1024) {
    input.value = "";
    emit("select", undefined);
    ElMessage.error("图片不能超过 5 MiB");
    return;
  }
  emit("select", file);
}
</script>

<template>
  <label :for="id">{{ label }}</label>
  <input
    :id="id"
    type="file"
    accept="image/jpeg,image/png"
    required
    :disabled="disabled"
    :aria-describedby="id + '-help'"
    @change="select"
  />
  <small :id="id + '-help'">JPG 或 PNG，最大 5 MiB</small>
</template>
