<script setup lang="ts">
import { useAuth } from "../../stores/auth";
import CityRide from "./CityRide.vue";
import Home from "./Home.vue";
import ActiveTripNotice from "../../components/ActiveTripNotice.vue";
const auth = useAuth();
</script>
<template>
  <ActiveTripNotice v-if="auth.demo" />
  <div v-if="auth.demo" class="mode-banner">
    <span>模拟车队演示 · 周围车辆及自动接单为演示数据</span>
    <RouterLink to="/passenger/book">切换常规用车 →</RouterLink>
  </div>
  <CityRide v-if="auth.demo" />
  <Home v-else regular />
</template>
<style scoped>
.mode-banner {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  justify-content: space-between;
  padding: 10px 14px;
  border-radius: 10px;
  background: #fff3dd;
  color: #805712;
  font-size: 12px;
}
a {
  color: #176e57;
  font-weight: 600;
}
</style>
