<script setup lang="ts">
import CityRide from "./CityRide.vue";
</script>
<template>
  <section class="simulation-banner">
    <div>
      <b>模拟场景 · 乘客端</b>
      <p>
        此处创建的订单只对同场景司机开放。由司机输入场景码加入、接单并控制模拟行程；乘客负责下单、观察、测试支付和评价。
      </p>
    </div>
    <RouterLink to="/passenger/simulator">场景码与设置</RouterLink>
    <RouterLink to="/passenger">退出演示，返回实际用车</RouterLink>
  </section>
  <CityRide />
</template>
<style>
.passenger-subpage:has(.simulation-banner) {
  max-width: 1120px;
  padding: 16px 0 100px;
}
</style>
<style scoped>
.simulation-banner {
  background: #fff3dd;
  border: 1px solid #eed7a3;
  border-radius: 12px;
  padding: 14px;
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  align-items: center;
  margin-bottom: 12px;
  font-size: 13px;
}
p {
  margin: 6px 0;
  line-height: 1.6;
}
a {
  color: #176e57;
  font-weight: 600;
}
</style>
