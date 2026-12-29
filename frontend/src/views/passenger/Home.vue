<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { ArrowRight, Switch } from "@element-plus/icons-vue";
import type { Types } from "../../api/http";
import { preview } from "../../api/intelligent";
import { contacts } from "../../api/passenger";
import TripMap from "../../components/TripMap.vue";
import { useAuth } from "../../stores/auth";
import { vehicles } from "./fixtures";
import { businessTime, reservationMessage } from "./trip";
import { useQuery } from "./useQuery";

const props = defineProps<{ reservation?: boolean }>();
const auth = useAuth();
const places: Types["Place"][] = ["北门", "图书馆", "体育馆"];
const origin = ref(places[0]),
  destination = ref(places[1]);
const departure = ref("");
const validation = ref("");
const sameStop = computed(() => origin.value === destination.value);

const {
  data: estimate,
  loading,
  failed,
  load,
  reset,
} = useQuery(async () => {
  const result = await preview(origin.value, destination.value);
  return { ...result, receivedAt: businessTime.format(new Date()) };
});
const {
  data: list,
  loading: contactLoading,
  failed: contactFailed,
  load: loadContacts,
} = useQuery(contacts);
onMounted(loadContacts);
watch([origin, destination, departure, () => props.reservation], () => {
  validation.value = "";
  reset();
});
function query() {
  if (loading.value || sameStop.value || !auth.demo) return;
  validation.value = props.reservation
    ? reservationMessage(departure.value)
    : "";
  if (!validation.value) void load();
}
function swap() {
  [origin.value, destination.value] = [destination.value, origin.value];
}
</script>
<template>
  <h1>{{ reservation ? "预约用车" : "你好，" + auth.user?.display_name }}</h1>
  <div class="planner">
    <section class="panel">
      <div class="modes" role="group" aria-label="用车方式">
        <RouterLink to="/passenger">现在出发</RouterLink>
        <RouterLink to="/passenger/reservation">预约用车</RouterLink>
      </div>
      <h2>路线预览</h2>
      <template v-if="auth.demo">
        <div class="stops">
          <label
            >起点<select aria-label="起点" v-model="origin">
              <option v-for="p in places" :key="p">{{ p }}</option>
            </select></label
          >
          <button class="link" aria-label="交换地点" @click="swap">
            <Switch />
          </button>
          <label
            >终点<select aria-label="终点" v-model="destination">
              <option v-for="p in places" :key="p">{{ p }}</option>
            </select></label
          >
        </div>
        <label v-if="reservation" class="time"
          >出发时间（北京时间）
          <input
            v-model="departure"
            type="datetime-local"
            :aria-invalid="!!validation"
            aria-describedby="time-note"
          />
          <span id="time-note" aria-live="polite">{{
            validation || "可选 30 分钟后至 7 天内的时间"
          }}</span>
        </label>
        <p class="note">
          {{ vehicles[0].name }} · 仅供预览，不会{{
            reservation ? "提交预约" : "发起叫车"
          }}。
        </p>
        <button class="primary" :disabled="loading || sameStop" @click="query">
          {{
            sameStop
              ? "请选择不同的地点"
              : loading
                ? "正在获取预估…"
                : failed
                  ? "重试预估"
                  : "查看预估"
          }}
        </button>
        <p v-if="failed" role="alert" class="error">
          路线预估失败，已保留选点，请重试。
        </p>
        <div v-if="estimate" role="status" class="estimate">
          <b
            >{{ estimate.distance_m / 1000 }} 公里　{{
              estimate.duration_s / 60
            }}
            分钟　¥{{ estimate.estimated_fare }}</b
          >
          <small>模拟预估 · 北京时间 {{ estimate.receivedAt }}</small>
        </div>
      </template>
      <p v-else>
        正式地图和报价尚未接入，暂时无法{{ reservation ? "预约" : "叫车" }}。
      </p>
    </section>
    <TripMap
      v-if="auth.demo"
      v-model:origin="origin"
      v-model:destination="destination"
    />
    <section class="panel history">
      <h2>我的行程</h2>
      <RouterLink to="/passenger/history">历史行程 <ArrowRight /></RouterLink>
      <RouterLink v-if="auth.demo" to="/passenger/orders/example"
        >查看订单详情示例 <ArrowRight
      /></RouterLink>
    </section>
    <section class="panel">
      <h2>紧急联系人</h2>
      <div class="history">
        <RouterLink to="/passenger/contacts"
          >管理紧急联系人 <ArrowRight
        /></RouterLink>
        <RouterLink to="/profile">个人资料与实名状态 <ArrowRight /></RouterLink>
      </div>
      <p v-if="contactLoading" role="status">正在加载联系人…</p>
      <p v-else-if="contactFailed" role="alert">
        联系人加载失败。
        <button class="link" @click="loadContacts">重新加载</button>
      </p>
      <p v-else-if="!list?.length">暂无联系人</p>
      <template v-else
        ><p v-for="c in list" :key="c.id">
          {{ c.name }}　{{ c.phone }}
        </p></template
      >
    </section>
  </div>
</template>
<style scoped>
h1,
.panel p {
  overflow-wrap: anywhere;
}
.planner {
  display: grid;
  grid-template-columns: minmax(0, 4fr) minmax(0, 5.3fr);
  gap: 20px;
  clear: both;
}
.planner > section {
  min-width: 0;
}
.modes {
  display: flex;
  border-radius: 12px;
  padding: 4px;
  background: #edf4f0;
  margin-bottom: 20px;
}
.modes a {
  flex: 1;
  color: #47635c;
  font-weight: 600;
  text-align: center;
  border-radius: 9px;
  padding: 9px 0;
  text-decoration: none;
  box-shadow: none;
}
.modes .router-link-active {
  background: white;
  box-shadow: 0 1px 5px #18392e1a;
  color: #106451;
}
.stops {
  align-items: flex-end;
  margin-top: 10px;
}
.stops label {
  min-width: 0;
  flex: 1;
}
label,
.note {
  color: #526861;
  font-size: 14px;
}
.stops select,
.time input {
  margin-top: 5px;
  width: 100%;
  height: 46px;
}
.stops button {
  height: 46px;
}
.time {
  display: block;
  margin-top: 12px;
}
.time input {
  display: block;
  min-width: 0;
  border: 1px solid #d2dbd7;
  border-radius: 12px;
  padding: 0 10px;
  color: #1d4b40;
}
.time span,
small {
  display: block;
  font-size: 13px;
  margin-top: 4px;
}
.primary {
  margin-top: 15px;
}
.error,
.time input[aria-invalid="true"] + span {
  color: #aa3928;
}
.panel .estimate {
  background: #edf7ee;
  border-radius: 12px;
  padding: 12px 15px;
  margin-top: 16px;
  color: #106451;
}
.history a {
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: #106451;
  text-decoration: none;
  padding-top: 12px;
}
.history a:hover {
  text-decoration: underline;
}
.history svg {
  width: 16px;
}
@media (max-width: 800px) {
  .planner {
    grid-template-columns: minmax(0, 1fr);
    gap: 14px;
  }
}
</style>
