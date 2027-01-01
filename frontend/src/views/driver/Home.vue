<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { useRouter } from "vue-router";
import type { Types } from "../../api/http";
import { driverInfo, hall, setOnline } from "../../api/driver";
import { acceptOrder, rejectOffer } from "../../api/order";
import CityDesk from "./CityDesk.vue";
import { useAuth } from "../../stores/auth";
import {
  dispatchPreference,
  setDispatchPreference,
} from "../../api/experience";

const router = useRouter();
const info = ref<Types["DriverProfileDTO"]>();
const board = ref<Types["Page_HallOrderSummary_"]>();
const vehicle = ref("");
const message = ref("");
const busy = ref(false);
let timer: ReturnType<typeof setInterval> | undefined;
const offerKeys = new Map<string, string>();
const showSimulation = ref(false);
const auth = useAuth();
const preference = ref<Types["DispatchPreference"]["mode"]>();
async function changePreference(mode: Types["DispatchPreference"]["mode"]) {
  if (busy.value) return;
  busy.value = true;
  try {
    preference.value = (await setDispatchPreference(mode)).mode;
    message.value = "接单偏好已生效";
    await load();
  } catch {
    message.value = "切换失败，请先完成当前行程或处理待应答指派";
  } finally {
    busy.value = false;
  }
}

async function respond(accept: boolean) {
  const offer = info.value?.pending_offer;
  if (!offer || busy.value) return;
  busy.value = true;
  const action = `${offer.id}:${accept}`;
  const key = offerKeys.get(action) ?? crypto.randomUUID();
  offerKeys.set(action, key);
  try {
    if (accept) {
      await acceptOrder(
        offer.order_id,
        {
          expected_version: offer.expected_version,
          offer_id: offer.id,
        },
        key,
      );
      await router.push("/driver/trip");
    } else {
      await rejectOffer(offer.id, { reason: "司机暂不便接取" }, key);
      await load();
    }
  } catch {
    message.value = "应答未确认，请刷新后重试";
    await load();
  } finally {
    busy.value = false;
  }
}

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
    preference.value = (await dispatchPreference()).mode;
    const usable = info.value.vehicles.filter(
      (v) => v.enabled && v.approval_status === "APPROVED",
    );
    if (!usable.some((v) => v.id === vehicle.value))
      vehicle.value = info.value.active_vehicle_id ?? usable[0]?.id ?? "";
    if (
      info.value.online &&
      !info.value.pending_offer &&
      preference.value !== "PLATFORM"
    )
      await loadHall();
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

onMounted(() => {
  void load();
  timer = setInterval(() => {
    if (!busy.value) void load();
  }, 2000);
});
onUnmounted(() => clearInterval(timer));
</script>
<template>
  <button
    v-if="auth.demo"
    class="link"
    @click="showSimulation = !showSimulation"
  >
    {{ showSimulation ? "返回常规司机工作台" : "进入模拟车队演示" }}
  </button>
  <CityDesk v-if="showSimulation" />
  <details v-else open class="driver-operations">
    <summary>常规出车管理与订单操作</summary>
    <h1>司机工作台</h1>
    <section class="panel dispatch-settings">
      <h2>接单方式</h2>
      <div role="group" aria-label="常规接单方式">
        <button
          v-for="mode in ['PLATFORM', 'HALL', 'BOTH'] as const"
          :key="mode"
          :disabled="busy || !preference"
          :aria-pressed="preference === mode"
          @click="changePreference(mode)"
        >
          {{
            mode === "PLATFORM"
              ? "平台智能派单"
              : mode === "HALL"
                ? "自主抢单"
                : "派单与抢单兼收"
          }}
        </button>
      </div>
      <small
        >平台派单根据接驾道路距离、时间、评分和近期负载匹配；抢单模式不参与平台自动匹配。</small
      >
    </section>
    <div class="columns" v-if="info">
      <section class="panel">
        <h2>出车状态</h2>
        <p>{{ info.online ? "已出车" : "未出车" }}</p>
        <p>
          资质审核　{{
            info.qualification_status === "APPROVED"
              ? "已通过"
              : "未通过或待审核"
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
          <button
            :disabled="
              busy || !!info.pending_offer || (!info.online && !vehicle)
            "
            @click="toggle"
          >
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
        <p>
          <RouterLink class="link" to="/driver/reviews">我的评价</RouterLink>
        </p>
      </section>
      <section class="panel">
        <h2>我的车辆</h2>
        <p v-for="v of info.vehicles" :key="v.id">{{ v.plate_no }}</p>
        <p v-if="!info.vehicles.length">暂无启用车辆</p>
      </section>
    </div>
    <section class="panel" v-if="info?.pending_offer">
      <h2>等待应答的指派</h2>
      <p>
        {{ info.pending_offer.origin.name }} →
        {{ info.pending_offer.destination.name }}
      </p>
      <p>预估 {{ info.pending_offer.estimated_fare }} 元</p>
      <p v-if="info.pending_offer.appointment_at">
        预约出发
        {{
          new Date(info.pending_offer.appointment_at).toLocaleString("zh-CN", {
            timeZone: "Asia/Shanghai",
          })
        }}
      </p>
      <p>
        应答截止
        {{
          new Date(info.pending_offer.deadline).toLocaleTimeString("zh-CN", {
            timeZone: "Asia/Shanghai",
          })
        }}
      </p>
      <button :disabled="busy" @click="respond(true)">接受指派</button>
      <button :disabled="busy" @click="respond(false)">拒绝指派</button>
    </section>
    <section
      class="panel"
      v-if="
        info && info.online && !info.pending_offer && preference !== 'PLATFORM'
      "
    >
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
  </details>
</template>
<style scoped>
.driver-operations {
  margin-top: 28px;
}
.driver-operations summary {
  cursor: pointer;
  color: #71858d;
  padding: 14px 0;
}
.dispatch-settings [role="group"] {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}
.driver-operations button:not(.link) {
  padding: 10px 16px;
  border-radius: 9px;
  background: #eef4f1;
  color: #225f4d;
  margin: 4px 8px 4px 0;
  min-height: 42px;
}
.dispatch-settings button[aria-pressed="true"] {
  background: #176e57;
  color: white;
  box-shadow: 0 2px 6px #176e5726;
}
.driver-operations button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.dispatch-settings small {
  display: block;
  color: #667b72;
  line-height: 1.7;
}
</style>
