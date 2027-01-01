<script setup lang="ts">
import { computed } from "vue";
import { useCity } from "../../composables/useCity";
const { scene, active, loading, message, refresh } = useCity();
const latest = computed(() => active.value ?? scene.value?.orders[0]);
async function copy() {
  try {
    await navigator.clipboard.writeText(scene.value!.id);
    message.value = "场景码已复制";
  } catch {
    message.value = "请手动复制场景码";
  }
}
</script>
<template>
  <div class="ride-experience">
    <h1>模拟场景 · 乘客与场景信息</h1>
    <p>
      乘客只负责选择路线、下单、观察、测试支付和评价。接单、接驾、上车和送达由司机端操作。
    </p>
    <RouterLink to="/passenger/simulation">返回模拟叫车</RouterLink> ·
    <RouterLink to="/passenger">实际用车首页</RouterLink>
    <p v-if="loading">正在读取场景…</p>
    <p v-if="message" role="alert">{{ message }}</p>
    <section v-if="scene" class="card">
      <h2>{{ scene.city }} · 场景码</h2>
      <div class="scene-code">
        <code>{{ scene.id }}</code
        ><button @click="copy">复制场景码</button>
      </div>
      <p>
        在另一浏览器配置或无痕窗口登录司机账号，进入“独立模拟场景”，输入以上场景码加入。加入后由司机选择抢单或平台派单。
      </p>
      <p>
        已加入司机 {{ scene.drivers.filter((d) => !d.simulated).length }} 名 ·
        虚拟背景车 {{ scene.drivers.filter((d) => d.simulated).length }} 辆
      </p>
      <ul>
        <li v-for="driver in scene.drivers" :key="driver.id">
          {{ driver.name }} ·
          {{ driver.simulated ? "旧版背景车" : "司机账号（模拟定位）" }} ·
          {{ driver.state }}
        </li>
      </ul>
      <p v-if="latest">
        最近订单：{{ latest.display_status }} · {{ latest.origin.name }} →
        {{ latest.destination.name }}
      </p>
      <RouterLink v-if="latest" :to="'/passenger/orders/' + latest.id"
        >查看行程、测试支付和评价 →</RouterLink
      >
      <p>
        场景订单及模拟位置与实际调度隔离；未加入司机时没有车辆，不会伪造接单成功。
      </p>
      <RouterLink to="/passenger/history?mode=SIMULATION"
        >查看模拟场景历史订单 →</RouterLink
      >
      <button @click="refresh">刷新场景状态</button>
    </section>
    <p v-else-if="!loading">尚无场景，请进入模拟叫车页面选择城市创建。</p>
  </div>
</template>
<style src="../../styles/city-ride.css"></style>
