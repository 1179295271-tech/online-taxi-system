<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useRouter } from "vue-router";
import type { Types } from "../../api/http";
import { driverInfo, driverWorkspace, hall, setOnline } from "../../api/driver";
import { acceptOrder, rejectOffer } from "../../api/order";
import TripMap from "../../components/TripMap.vue";
import DriverTracking from "../../components/DriverTracking.vue";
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
const workspace = ref<Types["DriverWorkspace"]>();
const auth = useAuth();
const preference = ref<Types["DispatchPreference"]["mode"]>();
const pairedMember = computed(
  () =>
    !!workspace.value?.scenario_id &&
    workspace.value.scenario_id === workspace.value.experience_scene_id,
);
const showHall = computed(
  () =>
    !!info.value &&
    !!workspace.value &&
    (!workspace.value.scenario_id || pairedMember.value) &&
    (info.value.online || !!workspace.value.experience_scene_id) &&
    !workspace.value.active_order &&
    !info.value.pending_offer &&
    !!preference.value &&
    preference.value !== "PLATFORM",
);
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
    workspace.value = await driverWorkspace();
    if (workspace.value.scenario_id && !pairedMember.value) {
      board.value = undefined;
      return;
    }
    preference.value = (await dispatchPreference()).mode;
    const usable = info.value.vehicles.filter(
      (v) => v.enabled && v.approval_status === "APPROVED",
    );
    if (!usable.some((v) => v.id === vehicle.value))
      vehicle.value = info.value.active_vehicle_id ?? usable[0]?.id ?? "";
    if (showHall.value) await loadHall();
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
  const action = `hall:${order.id}:${order.version}`;
  const key = offerKeys.get(action) ?? crypto.randomUUID();
  offerKeys.set(action, key);
  try {
    const accepted = await acceptOrder(
      order.id,
      { expected_version: order.version },
      key,
    );
    await router.push(
      accepted.scenario_id ? "/driver/simulation" : "/driver/trip",
    );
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
  <p>
    <b>实际业务 · 司机端</b>
    <RouterLink v-if="auth.demo" to="/driver/simulation"
      >历史模拟场景 →</RouterLink
    >
  </p>
  <section v-if="workspace?.scenario_id" class="panel">
    <h2>
      {{
        pairedMember
          ? workspace.active_order
            ? "进行中的行程"
            : "司机工作台"
          : "当前账号仍在模拟场景中"
      }}
    </h2>
    <p v-if="!pairedMember">
      模拟定位不会用于实际订单。请返回模拟场景完成行程并退出，再重新出车和开启真实定位。
    </p>
    <RouterLink to="/driver/simulation"
      >{{
        pairedMember
          ? workspace.active_order
            ? "继续行程"
            : "管理体验出车状态"
          : "返回已加入的模拟场景"
      }}
      →</RouterLink
    >
  </section>
  <div v-else class="driver-operations">
    <h1>司机工作台</h1>
    <DriverTracking
      v-if="workspace && !workspace.active_order?.driver_simulation"
    />
    <section class="panel">
      <h2>附近叫车与司机地图</h2>
      <p>
        仅接收服务半径
        {{ ((workspace?.radius_m ?? 5000) / 1000).toFixed(1) }}
        公里内的实际订单；须出车并上传15秒内真实定位。无可用订单时保持空白。
      </p>
      <TripMap
        v-if="workspace?.position?.source === 'REAL'"
        auto-load
        follow-vehicle
        camera-key="real-driver"
        :origin="workspace.position"
        :position="workspace.position"
        :position-stale="
          Date.now() - Date.parse(workspace.position.collected_at) > 15000
        "
        :stops="
          (board?.items ?? [])
            .filter((o) => !o.paired_experience)
            .map((o) => ({
              ...o.origin,
              node_id: null,
              coord_system: 'GCJ02' as const,
              source: 'AMAP' as const,
            }))
        "
      />
      <p v-else>尚无真实定位，请出车并开启设备定位后查看地图。</p>
      <RouterLink
        v-if="
          auth.demo &&
          workspace?.active_order &&
          (workspace.active_order.driver_simulation ||
            workspace.active_order.status === 'ACCEPTED')
        "
        :to="'/driver/simulation/orders/' + workspace.active_order.id"
        >{{
          workspace.active_order.driver_simulation
            ? "继续模拟行程"
            : "模拟运行这单"
        }}
        →</RouterLink
      >
      <RouterLink
        v-if="
          workspace?.active_order && !workspace.active_order.driver_simulation
        "
        to="/driver/trip"
        >继续行程：{{ workspace.active_order.display_status }} ·
        {{ workspace.active_order.origin.name }} →
        {{ workspace.active_order.destination.name }} →</RouterLink
      >
    </section>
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
  </div>
  <div v-if="showHall" class="driver-operations">
    <section class="panel">
      <h2>听单大厅</h2>
      <p v-if="pairedMember && message" role="status">{{ message }}</p>
      <p v-if="!board">位置未更新或资格不足时无法查看可抢订单</p>
      <template v-else>
        <p v-if="!board.items.length">暂无可抢订单</p>
        <ul>
          <li v-for="o of board.items" :key="o.id">
            <small v-if="o.paired_experience">本机体验 · </small>
            {{ o.origin.name }} → {{ o.destination.name }}　预估
            {{ o.estimated_fare ?? "—" }} 元　截止
            {{ o.accept_deadline }}
            <button :disabled="busy" @click="grab(o)">抢单</button>
          </li>
        </ul>
      </template>
    </section>
  </div>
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
