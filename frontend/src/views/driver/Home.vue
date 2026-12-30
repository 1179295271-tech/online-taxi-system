<script setup lang="ts">
import { ref, onMounted } from "vue";
import type { Types } from "../../api/http";
import { driverInfo } from "../../api/driver";
const info = ref<Types["DriverProfileDTO"]>();
onMounted(async () => {
  try {
    info.value = await driverInfo();
  } catch {
    /* shown by interceptor */
  }
});
</script>
<template>
  <h1>司机工作台</h1>
  <div class="columns" v-if="info">
    <section class="panel">
      <h2>出车状态</h2>
      <p>{{ info.online ? "已出车" : "未出车" }}</p>
      <p>
        资质审核　{{
          info.qualification_status === "APPROVED" ? "已通过" : "未通过或待审核"
        }}
      </p>
    </section>
    <section class="panel">
      <h2>我的车辆</h2>
      <p v-for="v of info.vehicles" :key="v.id">{{ v.plate_no }}</p>
      <p v-if="!info.vehicles.length">暂无启用车辆</p>
    </section>
  </div>
</template>
