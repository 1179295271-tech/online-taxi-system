<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { List, Location, MapLocation, Van } from "@element-plus/icons-vue";
import { useRouter } from "vue-router";
import type { Types } from "../../api/http";
import { driverInfo, driverWorkspace, hall, setOnline } from "../../api/driver";
import { acceptOrder, rejectOffer } from "../../api/order";
import { cityApi } from "../../api/city";
import TripMap from "../../components/TripMap.vue";
import { driverRating } from "../../components/driverRating";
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
const showWorkbench = computed(
  () => !workspace.value?.scenario_id || pairedMember.value,
);
const mapPosition = computed(() => {
  const position = workspace.value?.position;
  return position?.source === (pairedMember.value ? "SIMULATED" : "REAL")
    ? position
    : undefined;
});
const showHall = computed(
  () =>
    !!info.value &&
    !!workspace.value &&
    showWorkbench.value &&
    (info.value.online || !!workspace.value.experience_scene_id) &&
    !workspace.value.active_order &&
    !info.value.pending_offer &&
    !!preference.value &&
    preference.value !== "PLATFORM",
);
const modeLabels = {
  PLATFORM: "平台派单",
  HALL: "自主抢单",
  BOTH: "派单与抢单",
} as const;
const clock = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});
const appointment = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
const emptyTitle = computed(() => {
  if (!info.value || !workspace.value || !preference.value)
    return "正在读取工作台";
  if (preference.value === "PLATFORM") return "当前仅接收平台指派";
  if (!showHall.value) return "出车后可查看附近订单";
  return board.value ? "暂无可抢订单" : "正在获取订单，请确认定位与接单资格";
});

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
    if (pairedMember.value) await cityApi.leave();
    else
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
  <div class="driver-desk">
    <h1>司机工作台</h1>
    <div v-if="info" class="score-links">
      <RouterLink to="/driver/reviews"
        >服务评分
        <strong>{{ driverRating(info.average_score) }}</strong></RouterLink
      >
      <RouterLink
        v-if="
          info.simulation_average_score ||
          pairedMember ||
          workspace?.scenario_id
        "
        to="/driver/reviews?mode=SIMULATION"
        >体验评分
        <strong>{{
          driverRating(info.simulation_average_score)
        }}</strong></RouterLink
      >
    </div>
    <p v-if="message" role="status" class="notice">{{ message }}</p>
    <div class="desk-grid">
      <div class="stack">
        <section
          v-if="
            workspace?.active_order || (workspace?.scenario_id && !pairedMember)
          "
          class="desk-card"
        >
          <h2>
            {{
              workspace.active_order ? "进行中的行程" : "当前账号仍在模拟场景中"
            }}
          </h2>
          <p v-if="workspace.active_order">
            {{ workspace.active_order.display_status }} ·
            {{ workspace.active_order.origin.name }} →
            {{ workspace.active_order.destination.name }}
          </p>
          <p v-if="workspace.scenario_id && !pairedMember">
            请返回模拟场景完成行程并退出，再重新出车和开启真实定位。
          </p>
          <div class="actions">
            <RouterLink v-if="workspace.scenario_id" to="/driver/simulation"
              >{{
                pairedMember ? "继续行程" : "返回已加入的模拟场景"
              }}
              →</RouterLink
            >
            <template v-else-if="workspace.active_order">
              <RouterLink
                v-if="!workspace.active_order.driver_simulation"
                to="/driver/trip"
                >继续行程 →</RouterLink
              >
              <RouterLink
                v-if="
                  auth.demo &&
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
            </template>
          </div>
        </section>
        <section
          v-if="!workspace?.scenario_id && info?.pending_offer"
          class="desk-card"
        >
          <h2>等待应答的指派</h2>
          <div class="route">
            <span>{{ info.pending_offer.origin.name }}</span
            ><span>{{ info.pending_offer.destination.name }}</span>
          </div>
          <p>
            预估车费 {{ info.pending_offer.estimated_fare }} 元 · 应答截止
            {{ clock.format(new Date(info.pending_offer.deadline)) }}
          </p>
          <p v-if="info.pending_offer.appointment_at">
            预约出发
            {{
              appointment.format(new Date(info.pending_offer.appointment_at))
            }}
          </p>
          <div class="actions">
            <button
              class="accept-button"
              :disabled="busy"
              @click="respond(true)"
            >
              接受指派</button
            ><button class="secondary" :disabled="busy" @click="respond(false)">
              拒绝指派
            </button>
          </div>
        </section>
        <section
          v-if="
            !workspace?.active_order && !info?.pending_offer && showWorkbench
          "
          class="desk-card hall"
        >
          <div class="card-title">
            <h2><List aria-hidden="true" />听单大厅</h2>
            <span v-if="showHall && board" class="count"
              >{{ board.items.length }} 单可抢</span
            >
          </div>
          <ul v-if="showHall && board?.items.length" class="orders">
            <li v-for="o in board.items" :key="o.id">
              <div class="order-head">
                <b>{{ o.appointment_at ? "预约用车" : "即时用车" }}</b
                ><span v-if="o.paired_experience">本机体验</span>
              </div>
              <div class="route">
                <span>{{ o.origin.name }}</span
                ><span>{{ o.destination.name }}</span>
              </div>
              <p v-if="o.appointment_at">
                预约出发 {{ appointment.format(new Date(o.appointment_at)) }}
              </p>
              <div class="order-bottom">
                <div>
                  <small>预估车费</small
                  ><b class="fare"
                    >{{ o.estimated_fare ?? "—" }}<small> 元</small></b
                  >
                </div>
                <div class="order-action">
                  <small
                    >{{ clock.format(new Date(o.accept_deadline)) }} 截止</small
                  ><button
                    class="accept-button"
                    :disabled="busy"
                    @click="grab(o)"
                  >
                    抢单
                  </button>
                </div>
              </div>
            </li>
          </ul>
          <div v-else class="empty">
            <Location aria-hidden="true" /><b>{{ emptyTitle }}</b
            ><span v-if="showHall && board"
              >附近有符合条件的订单时，将自动显示在这里。</span
            >
          </div>
        </section>
        <section v-if="showWorkbench" class="desk-card map-card">
          <div class="card-title">
            <h2><MapLocation aria-hidden="true" />附近订单地图</h2>
            <small v-if="pairedMember">体验车队位置</small>
            <small v-else
              >服务半径
              {{ ((workspace?.radius_m ?? 5000) / 1000).toFixed(1) }}
              公里</small
            >
          </div>
          <TripMap
            v-if="mapPosition"
            auto-load
            follow-vehicle
            :camera-key="pairedMember ? 'experience-driver' : 'real-driver'"
            :city-center="mapPosition"
            :position="mapPosition"
            :position-stale="
              Date.now() - Date.parse(mapPosition.collected_at) > 15000
            "
            :stops="
              (board?.items ?? [])
                .filter((o) => !!o.paired_experience === pairedMember)
                .map((o) => ({
                  ...o.origin,
                  node_id: null,
                  coord_system: 'GCJ02' as const,
                  source: 'AMAP' as const,
                }))
            "
          />
          <p v-else class="map-empty">
            {{
              pairedMember
                ? "等待体验车辆位置更新。"
                : "出车并开启设备定位后，可查看附近的上车点。"
            }}
          </p>
          <DriverTracking
            v-if="
              workspace &&
              !workspace.scenario_id &&
              !workspace.active_order?.driver_simulation
            "
          />
        </section>
      </div>
      <aside class="stack">
        <section v-if="showWorkbench && info" class="shift">
          <div class="card-title">
            <h2>
              {{
                pairedMember
                  ? "体验出车状态"
                  : workspace?.experience_scene_id
                    ? "常规出车状态"
                    : "出车状态"
              }}
            </h2>
            <Van aria-hidden="true" />
          </div>
          <b class="shift-state">{{ info.online ? "已出车" : "未出车" }}</b>
          <div class="shift-details">
            <span>资质审核</span
            ><b>{{
              info.qualification_status === "APPROVED"
                ? "已通过"
                : "未通过或待审核"
            }}</b>
            <label for="shift-car">当班车辆</label
            ><select v-if="!info.online" id="shift-car" v-model="vehicle">
              <option v-if="!info.vehicles.length" value="">暂无车辆</option>
              <option v-for="v in info.vehicles" :key="v.id" :value="v.id">
                {{ v.plate_no }}
              </option></select
            ><b v-else>{{
              info.vehicles.find((v) => v.id === info?.active_vehicle_id)
                ?.plate_no ?? "—"
            }}</b>
          </div>
          <button
            class="shift-button"
            :disabled="
              busy ||
              !!info.pending_offer ||
              (pairedMember
                ? !!workspace?.active_order
                : !info.online && !vehicle)
            "
            @click="toggle"
          >
            {{
              pairedMember ? "退出体验并收车" : info.online ? "收车" : "出车"
            }}
          </button>
        </section>
        <section v-if="showWorkbench" class="desk-card">
          <h2>接单方式</h2>
          <div
            role="group"
            :aria-label="pairedMember ? '体验接单方式' : '常规接单方式'"
            class="modes"
          >
            <button
              v-for="(label, mode) in modeLabels"
              :key="mode"
              :disabled="pairedMember || busy || !preference"
              :aria-pressed="
                pairedMember ? mode === 'HALL' : preference === mode
              "
              @click="changePreference(mode)"
            >
              {{ label }}
            </button>
          </div>
        </section>
        <section class="desk-card links">
          <h2>常用功能</h2>
          <RouterLink to="/driver/trip">进行中的行程</RouterLink
          ><RouterLink to="/driver/income">我的收入</RouterLink
          ><RouterLink to="/driver/reviews">我的评价</RouterLink>
          <RouterLink to="/driver/lost-items">遗失物品找回</RouterLink>
          <RouterLink
            v-if="pairedMember && !workspace?.active_order"
            to="/driver/simulation"
            >管理体验出车状态</RouterLink
          ><RouterLink v-else-if="auth.demo" to="/driver/simulation"
            >历史模拟场景</RouterLink
          >
          <details v-if="info && showWorkbench">
            <summary>我的车辆</summary>
            <p v-for="v in info.vehicles" :key="v.id">{{ v.plate_no }}</p>
            <p v-if="!info.vehicles.length">暂无启用车辆</p>
          </details>
        </section>
      </aside>
    </div>
  </div>
</template>
<style scoped>
.score-links {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1.25rem;
  margin: 0 0 1rem;
}
.score-links a {
  text-decoration: none;
  color: #425951;
}
.score-links strong {
  margin-left: 0.25rem;
  color: #195d47;
  font-variant-numeric: tabular-nums;
}

.driver-desk {
  --ink: #173f35;
  --muted: #576d64;
  --accent: #11674e;
  color: var(--ink);
}
.driver-desk h1 {
  margin: 0 0 20px;
  line-height: 1.3;
}
.desk-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(260px, 32%);
  gap: 20px;
  align-items: start;
  clear: both;
}
.stack {
  display: grid;
  gap: 16px;
  min-width: 0;
}
.desk-card,
.shift {
  padding: 22px 24px;
  background: white;
  border: 1px solid #dbe5df;
  border-radius: 16px;
  min-width: 0;
}
.driver-desk h2 {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0;
  font-size: 18px;
  line-height: 1.45;
}
.card-title,
.actions,
.order-head,
.order-bottom,
.order-action {
  display: flex;
  align-items: center;
  gap: 12px;
}
.card-title,
.order-bottom {
  justify-content: space-between;
}
.card-title svg {
  width: 22px;
  height: 22px;
}
.driver-desk small,
.driver-desk p,
.empty span {
  color: var(--muted);
}
.driver-desk small,
.count {
  font-size: 13px;
}
.count {
  color: #23634e;
}
.orders {
  list-style: none;
  padding: 0;
  margin: 18px 0 0;
  display: grid;
  gap: 14px;
}
.orders li {
  border-radius: 12px;
  background: #f7faf8;
  border: 1px solid #deebe3;
  padding: 16px 18px;
}
.order-head b {
  font-size: 14px;
}
.order-head span {
  font-size: 12px;
  color: #597365;
  border-left: 1px solid #c8d8cf;
  padding-left: 12px;
}
.route {
  margin: 16px 0;
  display: grid;
  gap: 12px;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.route span {
  position: relative;
  padding-left: 22px;
}
.route span:before {
  content: "";
  position: absolute;
  left: 2px;
  top: 0.52em;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #29936c;
}
.route span:last-child:before {
  background: #c88347;
  border-radius: 2px;
}
.route span:first-child:after {
  content: "";
  position: absolute;
  left: 5px;
  top: calc(0.52em + 11px);
  height: calc(100% - 4px);
  border-left: 1px solid #c8d8cf;
}
.order-bottom {
  border-top: 1px solid #dce6df;
  padding-top: 12px;
  flex-wrap: wrap;
}
.fare {
  display: block;
  font-size: 22px;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
}
.accept-button,
.secondary,
.shift-button {
  padding: 8px 20px;
  border-radius: 9px;
  font-weight: 600;
  min-height: 40px;
}
.accept-button {
  color: white;
  background: var(--accent);
}
.secondary {
  background: #eaf1ec;
}
.empty {
  display: grid;
  justify-items: center;
  align-content: center;
  gap: 5px;
  text-align: center;
  min-height: 170px;
  border-top: 1px solid #e6ede8;
  margin-top: 14px;
}
.empty svg {
  width: 30px;
  height: 30px;
  color: #6b947f;
  margin-bottom: 4px;
}
.empty span,
.map-empty {
  font-size: 14px;
}
.shift {
  background: #174b3e;
  color: #fff;
  border-color: #174b3e;
}
.shift .card-title h2 {
  font-size: 15px;
  font-weight: 500;
  color: #dfefe6;
}
.shift .card-title svg {
  color: #b4d8c5;
}
.shift-state {
  display: block;
  font-size: 26px;
  line-height: 1.4;
  margin: 8px 0 16px;
}
.shift-details {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: #daebe3;
}
.shift-details b,
.shift-details select {
  justify-self: end;
  color: white;
}
.shift-details select {
  color: #193f33;
  background: #edf5ee;
  border: 0;
  border-radius: 5px;
  padding: 2px 6px;
  max-width: 100%;
}
.shift-button {
  width: 100%;
  background: #e6f4e8;
  color: #174b3e;
  margin-top: 16px;
}
.modes {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 14px;
}
.modes button {
  flex: 1 0 auto;
  padding: 8px;
  border-radius: 8px;
  border: 1px solid #dce6df;
  font-size: 13px;
}
.modes button[aria-pressed="true"] {
  background: #e1f1e7;
  border-color: #78a790;
  color: #155a40;
  font-weight: 600;
}
.links h2 {
  margin-bottom: 8px;
}
.links a,
.links summary {
  display: block;
  padding: 8px 0;
  border-top: 1px solid #edf1ee;
  text-decoration: none;
  font-size: 14px;
  color: var(--ink);
  cursor: pointer;
}
.links a:after {
  content: "›";
  float: right;
  color: #70867b;
}
.links summary {
  list-style: revert;
  display: list-item;
}
.actions {
  flex-wrap: wrap;
}
.actions a {
  color: var(--accent);
}
.map-card :deep(.tracking-bar) {
  margin-bottom: 0;
}
.notice {
  padding: 8px 12px;
  background: #eaf4ed;
  border-radius: 8px;
}
@media (max-width: 760px) {
  .desk-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 14px;
  }
  .desk-card,
  .shift {
    padding: 18px;
  }
  .desk-grid > .stack,
  .desk-grid > aside {
    display: contents;
  }
  .desk-grid .map-card {
    order: 2;
  }
  .desk-grid .links {
    order: 3;
  }
  .order-action {
    gap: 8px;
  }
}
</style>
