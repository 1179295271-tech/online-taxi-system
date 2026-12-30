<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import type { Types } from "../../api/http";
import { adminVehicleTypes } from "../../api/admin";
import { orderLabels } from "../passenger/trip";
import { adminRange, defaultReportRange, useAdminReport } from "./useMonitor";

const { data, loading, error, load } = useAdminReport();
const initial = defaultReportRange();
const start = ref(initial.start);
const end = ref(initial.end);
const vehicleTypeId = ref("");
const vehicles = ref<Types["VehicleTypeDTO"][]>([]);
const invalid = computed(
  () => !!start.value && !!end.value && start.value > end.value,
);
const maxDaily = computed(() =>
  Math.max(
    1,
    ...(data.value?.daily.map((point) => point.orders_created) ?? [1]),
  ),
);

async function search() {
  if (invalid.value) return;
  const range = adminRange(start.value, end.value);
  if (!range.from || !range.to) return;
  await load({
    from: range.from,
    to: range.to,
    vehicle_type_id: vehicleTypeId.value || undefined,
  });
}
onMounted(async () => {
  try {
    vehicles.value = (await adminVehicleTypes()).items;
  } catch {
    vehicles.value = [];
  }
  await search();
});
</script>
<template>
  <h1>运营报表</h1>
  <p>
    本页按业务记录统计。离线模拟结果请到
    <RouterLink class="link" to="/admin/algorithm-runs">算法实验</RouterLink>
    查看。
  </p>
  <form class="panel filters" @submit.prevent="search()">
    <label>开始日期<input v-model="start" type="date" /></label>
    <label>结束日期<input v-model="end" type="date" /></label>
    <label
      >车型
      <select v-model="vehicleTypeId">
        <option value="">全部车型</option>
        <option v-for="v of vehicles" :key="v.id" :value="v.id">
          {{ v.name }}
        </option>
      </select>
    </label>
    <button :disabled="loading || invalid">查询</button>
  </form>
  <p v-if="invalid" class="warning" role="alert">开始日期不能晚于结束日期。</p>
  <small v-else
    >区间为北京时间 [开始日 00:00, 结束次日
    00:00)；各指标口径见下方说明。</small
  >
  <p v-if="error" class="warning" role="alert">
    {{ error }}
    <button class="link" :disabled="loading" @click="search">重新加载</button>
  </p>
  <p v-if="loading && !data" role="status">正在加载报表…</p>
  <template v-if="data">
    <div class="columns">
      <section class="panel">
        <p>订单总数</p>
        <strong>{{ data.orders.total }}</strong>
        <small
          >即时 {{ data.orders.immediate }} · 预约
          {{ data.orders.reservation }}</small
        >
      </section>
      <section class="panel">
        <p>已完成 / 已取消</p>
        <strong
          >{{ data.orders.completed }} / {{ data.orders.cancelled }}</strong
        >
        <small>观测待核查 {{ data.orders.abnormal_observation }}</small>
      </section>
      <section class="panel">
        <p>成功收款</p>
        <strong>¥{{ data.payments.succeeded_total }}</strong>
        <small>{{ data.payments.succeeded_count }} 笔</small>
      </section>
      <section class="panel">
        <p>司机收入</p>
        <strong>¥{{ data.settlements.income_total }}</strong>
        <small>{{ data.settlements.income_count }} 笔入账</small>
      </section>
      <section class="panel">
        <p>退款冲正</p>
        <strong>¥{{ data.settlements.refund_total }}</strong>
        <small>{{ data.settlements.refund_count }} 笔冲正</small>
      </section>
      <section class="panel">
        <p>净收入</p>
        <strong>¥{{ data.settlements.net_income }}</strong>
        <small>司机收入 − 退款冲正</small>
      </section>
    </div>
    <section class="panel">
      <h2>按状态分布</h2>
      <p v-if="!data.orders.total">区间内没有订单。</p>
      <ul v-else class="bars">
        <li v-for="row of data.orders.by_status" :key="row.status">
          <span class="label">{{ orderLabels[row.status] }}</span>
          <span class="bar"
            ><i
              :style="{
                width: (row.count / data.orders.total) * 100 + '%',
              }"
            ></i
          ></span>
          <small>{{ row.count }}</small>
        </li>
      </ul>
    </section>
    <section class="panel">
      <h2>每日趋势（北京时间）</h2>
      <table>
        <thead>
          <tr>
            <th>日期</th>
            <th>新增订单</th>
            <th>成功收款笔数</th>
            <th>收款金额</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="point of data.daily" :key="point.date">
            <td>{{ point.date }}</td>
            <td>
              <span class="bar daily"
                ><i
                  :style="{
                    width: (point.orders_created / maxDaily) * 100 + '%',
                  }"
                ></i
              ></span>
              {{ point.orders_created }}
            </td>
            <td>{{ point.payments_succeeded }}</td>
            <td>¥{{ point.collected_total }}</td>
          </tr>
        </tbody>
      </table>
    </section>
    <section class="panel">
      <h2>统计口径</h2>
      <ul class="definitions">
        <li v-for="(text, key) in data.definitions" :key="key">
          <strong>{{ key }}</strong
          >：{{ text }}
        </li>
      </ul>
    </section>
  </template>
  <RouterLink class="link back" to="/admin">返回后台首页</RouterLink>
</template>
<style scoped>
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 12px;
}
.filters label {
  display: grid;
  gap: 4px;
  color: #59706a;
  font-size: 13px;
}
.columns {
  clear: both;
}
.panel {
  min-width: 0;
  overflow-wrap: anywhere;
}
small {
  display: block;
  color: #59706a;
  font-size: 13px;
  font-weight: 400;
}
.bars {
  list-style: none;
  padding: 0;
  margin: 0;
}
.bars li {
  display: grid;
  grid-template-columns: 8em minmax(0, 1fr) 3em;
  align-items: center;
  gap: 10px;
  margin: 8px 0;
}
.bars small {
  text-align: right;
}
.bar {
  display: inline-block;
  width: 100%;
  height: 12px;
  border-radius: 6px;
  background: #e3efe9;
  overflow: hidden;
  vertical-align: middle;
}
.bar i {
  display: block;
  height: 100%;
  background: #106451;
}
.bar.daily {
  width: 90px;
  margin-right: 6px;
}
table {
  width: 100%;
  border-collapse: collapse;
}
th,
td {
  text-align: left;
  padding: 6px 8px;
  border-bottom: 1px solid #e1e9e7;
}
.definitions li {
  margin: 6px 0;
  font-size: 13px;
  color: #47635c;
}
.warning {
  color: #a43b20;
}
</style>
