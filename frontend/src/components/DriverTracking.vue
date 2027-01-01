<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import { useDriverTracking } from "../composables/driverTracking";
const { enabled, busy, status, updated, start, stop, capture } =
  useDriverTracking();
const refresh = () => void capture();
onMounted(() => window.addEventListener("trip-started", refresh));
onUnmounted(() => window.removeEventListener("trip-started", refresh));
</script>
<template>
  <aside class="tracking-bar" aria-label="司机设备定位">
    <div>
      <b>设备定位</b><span role="status">{{ status }}</span
      ><small v-if="updated"
        >最近上传 {{ new Date(updated).toLocaleTimeString("zh-CN") }}</small
      >
    </div>
    <button v-if="!enabled" @click="start">开启真实定位</button
    ><button v-else @click="stop">停止上传</button>
    <small
      >请先出车。开启后约每5秒采集，设备 WGS84
      坐标经高德转换后上传平台，用于接驾和行程计费。关闭页面或浏览器后台挂起会中断；返回后请检查定位状态。</small
    >
    <span v-if="busy">正在采集…</span>
  </aside>
</template>
<style scoped>
.tracking-bar {
  margin: 12px 0;
  padding: 14px;
  border: 1px solid #cde2d8;
  background: #f3faf6;
  border-radius: 12px;
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.tracking-bar div {
  flex: 1;
  min-width: 160px;
}
span,
small {
  display: block;
  font-size: 12px;
  color: #536c65;
  margin-top: 4px;
}
button {
  padding: 10px;
  border-radius: 8px;
  background: #176e57;
  color: white;
}
.tracking-bar > small {
  flex-basis: 100%;
}
</style>
