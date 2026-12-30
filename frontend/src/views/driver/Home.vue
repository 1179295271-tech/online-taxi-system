<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import type { Types } from "../../api/http";
import { driverInfo, hall, setOnline } from "../../api/driver";
import { acceptOrder } from "../../api/order";

const router = useRouter();
const info = ref<Types["DriverProfileDTO"]>();
const board = ref<Types["Page_HallOrderSummary_"]>();
const vehicle = ref("");
const message = ref("");
const busy = ref(false);

async function loadHall() {
  try {
    board.value = await hall();
  } catch {
    board.value = undefined;
  }
}

async function load() {
  try {
    info.value = await driverInfo();
    const usable = info.value.vehicles.filter(
      (v) => v.enabled && v.approval_status === "APPROVED",
    );
    if (!usable.some((v) => v.id === vehicle.value))
      vehicle.value = info.value.active_vehicle_id ?? usable[0]?.id ?? "";
    if (info.value.online) await loadHall();
    else board.value = undefined;
  } catch {
    /* shown by interceptor */
  }
}

async function toggle() {
  if (!info.value || busy.value) return;
  busy.value = true;
  message.value = "";
  try {
    await setOnline(
      info.value.online
        ? { online: false }
        : { online: true, vehicle_id: vehicle.value },
    );
    await load();
  } catch {
    /* shown by interceptor */
  } finally {
    busy.value = false;
  }
}

async function grab(order: Types["HallOrderSummary"]) {
  if (busy.value) return;
  busy.value = true;
  message.value = "";
  try {
    await acceptOrder(
      order.id,
      { expected_version: order.version },
      crypto.randomUUID(),
    );
    await router.push("/driver/trip");
  } catch {
    message.value = "接单未成功，已刷新最新状态";
    await load();
  } finally {
    busy.value = false;
  }
}

onMounted(load);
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
      <p v-if="!info.online">
        <label
          >当班车辆　<select v-model="vehicle">
            <option v-for="v of info.vehicles" :key="v.id" :value="v.id">
              {{ v.plate_no }}
            </option>
          </select></label
        >
      </p>
      <p>
        <button :disabled="busy || (!info.online && !vehicle)" @click="toggle">
          {{ info.online ? "收车" : "出车" }}
        </button>
      </p>
      <p v-if="message">{{ message }}</p>
      <p>
        <RouterLink class="link" to="/driver/trip">进行中的行程</RouterLink>
      </p>
      <p>
        <RouterLink class="link" to="/driver/income">我的收入</RouterLink>
      </p>
    </section>
    <section class="panel">
      <h2>我的车辆</h2>
      <p v-for="v of info.vehicles" :key="v.id">{{ v.plate_no }}</p>
      <p v-if="!info.vehicles.length">暂无启用车辆</p>
    </section>
  </div>
  <section class="panel" v-if="info && info.online">
    <h2>听单大厅</h2>
    <p v-if="!board">位置未更新或资格不足时无法查看可抢订单</p>
    <template v-else>
      <p v-if="!board.items.length">暂无可抢订单</p>
      <ul>
        <li v-for="o of board.items" :key="o.id">
          {{ o.origin.name }} → {{ o.destination.name }}　预估
          {{ o.estimated_fare ?? "—" }} 元　截止
          {{ o.accept_deadline }}
          <button :disabled="busy" @click="grab(o)">抢单</button>
        </li>
      </ul>
    </template>
  </section>
</template>
