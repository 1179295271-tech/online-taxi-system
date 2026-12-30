<script setup lang="ts">
import { useRoute } from "vue-router";
import Brand from "../../components/Brand.vue";
import { businessTime, orderLabels } from "./trip";
import { useSharedTrip } from "./useSharedTrip";
const route = useRoute();
const { data, invalid, failed, loading, refresh } = useSharedTrip(
  () => route.hash,
);
const time = (s: string) => businessTime.format(new Date(s));
</script>
<template>
  <section class="auth-card">
    <Brand />
    <h1>行程分享</h1>
    <p v-if="invalid" role="alert">链接无效、已撤销或已过期。</p>
    <div v-else-if="failed" role="alert">
      暂时无法获取行程。
      <button class="link" :disabled="loading" @click="refresh">
        重新加载
      </button>
    </div>
    <template v-else-if="data">
      <div class="progress">
        <span>{{
          data.order_type === "RESERVATION" ? "预约用车" : "即时用车"
        }}</span>
        <h2 role="status">{{ orderLabels[data.status] }}</h2>
        <small v-if="data.simulated">教学模拟行程</small>
      </div>
      <dl>
        <dt>下单</dt>
        <dd>{{ time(data.created_at) }}</dd>
        <template v-if="data.appointment_at"
          ><dt>预约出发</dt>
          <dd>{{ time(data.appointment_at) }}</dd></template
        >
        <template v-if="data.started_at"
          ><dt>上车</dt>
          <dd>{{ time(data.started_at) }}</dd></template
        >
        <template v-if="data.ended_at"
          ><dt>送达</dt>
          <dd>{{ time(data.ended_at) }}</dd></template
        >
        <dt>分享失效</dt>
        <dd>{{ time(data.expires_at) }}</dd>
      </dl>
      <small>以上均为北京时间。页面每 15 秒更新，链接随时可能被撤销。</small>
      <button class="primary" :disabled="loading" @click="refresh">
        刷新行程
      </button>
    </template>
    <p v-else role="status">正在读取行程…</p>
  </section>
</template>
<style scoped>
.progress {
  background: #e9f5ee;
  color: #106451;
  padding: 18px 22px;
  border-radius: 14px;
}
h1 {
  font-size: 23px;
  margin: 20px 0 14px;
}
h2 {
  font-size: 28px;
  margin: 2px 0;
}
dl {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 10px;
  margin: 20px 0;
}
dd {
  margin: 0;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
dt,
small {
  color: #546e66;
}
</style>
