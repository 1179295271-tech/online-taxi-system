<script setup lang="ts">
import { ref, onScopeDispose } from "vue";
import { exportTrips, type ExportFormat } from "../../api/passengerServices";
import type { OrderFilters } from "../../api/order";
import { useAuth } from "../../stores/auth";
const props = defineProps<{
  filters: OrderFilters;
  total: number;
  dirty: boolean;
}>();
const auth = useAuth();
const busy = ref<ExportFormat>();
const error = ref("");
let disposed = false;
onScopeDispose(() => {
  disposed = true;
});
async function download(format: ExportFormat) {
  const owner = auth.user?.id;
  if (!owner || busy.value || props.dirty || !props.total || props.total > 1000)
    return;
  busy.value = format;
  error.value = "";
  try {
    const file = await exportTrips(props.filters, format);
    if (disposed || auth.user?.id !== owner) return;
    if (
      file.type.split(";")[0] !==
      (format === "pdf" ? "application/pdf" : "text/csv")
    )
      throw new Error("未收到有效文件，请重试。");
    const url = URL.createObjectURL(file);
    const a = document.createElement("a");
    a.href = url;
    a.download = "my-trips." + format;
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 30000);
  } catch (e) {
    error.value = e instanceof Error ? e.message : "导出失败，请稍后重试。";
  } finally {
    busy.value = undefined;
  }
}
</script>
<template>
  <section aria-label="导出行程" class="exports">
    <div>
      <b>导出筛选结果</b>
      <small v-if="dirty">请先应用筛选条件。</small>
      <small v-else-if="total > 1000"
        >共 {{ total }} 条，超过 1000 条，请缩小范围。</small
      >
      <small v-else>共 {{ total }} 条 · 不含姓名、电话及地址</small>
    </div>
    <div class="buttons">
      <button
        v-for="format in ['csv', 'pdf'] as const"
        :key="format"
        :disabled="!!busy || dirty || !total || total > 1000"
        @click="download(format)"
      >
        {{ busy === format ? "生成中…" : "导出 " + format.toUpperCase() }}
      </button>
    </div>
    <small v-if="error" role="alert">{{ error }}</small>
  </section>
</template>
<style scoped>
.exports,
.buttons {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.exports {
  justify-content: space-between;
  background: #f3f8f6;
  border-radius: 12px;
  padding: 14px 16px;
  margin: 16px 0;
}
small {
  display: block;
  color: #526963;
}
button {
  border: 1px solid #a0c2b5;
  border-radius: 9px;
  color: #106451;
  font-weight: 600;
  background: white;
  font-size: 14px;
  padding: 8px 12px;
}
[role="alert"] {
  color: #9e3921;
  flex-basis: 100%;
}
</style>
