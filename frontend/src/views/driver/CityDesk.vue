<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useCity } from "../../composables/useCity";
import { cityApi } from "../../api/city";
import { driverInfo } from "../../api/driver";
import { useAuth } from "../../stores/auth";
import TripMap from "../../components/TripMap.vue";
import DemoJourney from "../../components/DemoJourney.vue";
import { useRouter } from "vue-router";
const auth = useAuth();
const router = useRouter();
const {
  scene,
  active,
  capabilities,
  busy,
  loading,
  message,
  run,
  refresh,
  respond,
} = useCity();
const code = ref("");
const myDriverId = ref("");
const me = computed(() =>
  scene.value?.drivers.find((d) => d.id === myDriverId.value),
);
const tab = ref<"PLATFORM" | "HALL">("HALL");
const myTrip = computed(() =>
  scene.value?.orders.find(
    (o) =>
      o.driver?.id === myDriverId.value &&
      !["CANCELLED", "COMPLETED"].includes(o.status),
  ),
);
const legacyTrip = computed(() =>
  scene.value?.orders.find(
    (o) =>
      scene.value?.drivers.some((d) => d.simulated && d.id === o.driver?.id) &&
      ["ACCEPTED", "ARRIVED", "IN_TRIP", "WAIT_PAYMENT"].includes(o.status),
  ),
);
async function leave() {
  const result = await run(cityApi.leave);
  if (result) {
    scene.value = undefined;
    await router.push("/driver");
  }
}
async function join() {
  const result = await run(() => cityApi.join(code.value.trim()));
  if (result) {
    scene.value = result;
    await loadProfile();
  }
}
async function loadProfile() {
  const result = await run(driverInfo);
  if (result) myDriverId.value = result.driver_id;
}
void loadProfile();
watch(
  () => me.value?.preference,
  (value) => {
    if (value) tab.value = value;
  },
);
async function choosePreference(value: "PLATFORM" | "HALL") {
  if (!scene.value || !me.value) return;
  const result = await run(() => cityApi.preference(scene.value!.id, value));
  if (result) {
    scene.value = result;
    tab.value = value;
  }
}
const hallOrders = computed(
  () =>
    scene.value?.orders.filter(
      (o) =>
        o.status === "DISPATCHING" &&
        o.vehicle_type_id === me.value?.vehicle_type_id,
    ) ?? [],
);
const myOffer = computed(() =>
  scene.value?.orders.find(
    (o) => me.value?.order_id === o.id && me.value?.state === "OFFERED",
  ),
);
</script>
<template>
  <div class="ride-experience">
    <div class="ride-heading">
      <div>
        <span class="eyebrow">独立模拟场景 · 司机端</span>
        <h1>{{ auth.user?.display_name }}，出发接好每一单</h1>
        <p v-if="scene?.paired_experience">
          新订单会显示在司机工作台的听单大厅。
        </p>
        <p v-else>
          新订单请在实际工作台接单，再进入「模拟运行这单」。已有场景可输入原场景码继续。
        </p>
      </div>
      <span class="live-pill">{{
        me?.state === "BUSY"
          ? "服务中"
          : me?.state === "OFFLINE"
            ? "已收车"
            : me
              ? "正在听单"
              : "待加入场景"
      }}</span>
    </div>
    <p>
      <RouterLink to="/driver">返回实际司机工作台</RouterLink
      ><button
        v-if="scene"
        class="outline"
        :disabled="busy || me?.state === 'BUSY' || me?.state === 'OFFERED'"
        @click="leave"
      >
        退出场景并收车
      </button>
    </p>
    <div v-if="!scene?.paired_experience" class="city-toolbar">
      <label
        >城市场景
        <input
          v-model="code"
          placeholder="粘贴演示工具中的场景码"
          style="width: min(300px, 46vw)"
          aria-label="司机场景码" /></label
      ><button
        class="orange"
        :disabled="busy || code.trim().length !== 32"
        @click="join"
      >
        加入并开启模拟位置</button
      ><span class="sim-badge">仅本地演示 · 不使用真实 GPS</span>
    </div>
    <p class="ride-message" role="alert" v-if="message">{{ message }}</p>
    <p v-if="loading">正在加载司机场景…</p>
    <template v-if="scene">
      <p class="sim-badge">
        模拟场景 {{ scene.id }} · 不采集真实GPS · 订单与实际业务隔离
      </p>
      <DemoJourney
        v-if="myTrip"
        :scene-id="scene.id"
        :order-id="myTrip.id"
        :key="myTrip.id"
      />
      <section v-else-if="legacyTrip" class="card">
        <h2>恢复旧版虚拟司机订单</h2>
        <p>这是一笔历史模拟订单，加入场景的司机可继续控制，以保留已有进度。</p>
        <DemoJourney
          :scene-id="scene.id"
          :order-id="legacyTrip.id"
          :key="legacyTrip.id"
        />
      </section>
      <div class="driver-overview">
        <div class="card">
          <span>当前城市</span><strong>{{ scene.city }}</strong>
        </div>
        <div class="card">
          <span>车队在线</span
          ><strong
            >{{ scene.drivers.filter((d) => d.state !== "OFFLINE").length }}
            <small>辆</small></strong
          >
        </div>
        <div class="card">
          <span>大厅待接</span
          ><strong>{{ hallOrders.length }} <small>单</small></strong>
        </div>
      </div>
      <div
        class="driver-city-grid"
        :class="{ 'paired-journey': scene.paired_experience }"
      >
        <section v-if="!scene.paired_experience" class="card">
          <div class="ride-tabs">
            <button
              :class="{ selected: tab === 'PLATFORM' }"
              @click="choosePreference('PLATFORM')"
              :disabled="
                busy || !me || me.state === 'BUSY' || me.state === 'OFFERED'
              "
            >
              平台派单</button
            ><button
              :class="{ selected: tab === 'HALL' }"
              @click="choosePreference('HALL')"
              :disabled="
                busy || !me || me.state === 'BUSY' || me.state === 'OFFERED'
              "
            >
              抢单大厅
            </button>
          </div>
          <p class="fine">
            {{
              me?.preference === "HALL"
                ? "自主抢单已开启，不参与平台自动匹配。"
                : "平台派单已开启，系统综合接驾效率与服务质量为你匹配。"
            }}
          </p>
          <template v-if="tab === 'PLATFORM'"
            ><article class="hall-order" v-if="myOffer && me">
              <span class="sim-badge">平台为你推荐</span>
              <h3>
                {{ myOffer.origin.name }} → {{ myOffer.destination.name }}
              </h3>
              <p>
                预估费用 <b>¥{{ myOffer.estimated_fare }}</b>
              </p>
              <p>
                接驾 {{ Math.ceil((me.pickup_s ?? 0) / 60) }} 分钟 ·
                {{ ((me.pickup_m ?? 0) / 1000).toFixed(1) }} km
              </p>
              <p class="fine">请在 30 秒应答期限内处理，超时将重新匹配。</p>
              <button
                class="orange"
                :disabled="busy"
                @click="respond(me, myOffer, 'ACCEPT')"
              >
                接受平台派单</button
              ><button
                class="cancel-ride"
                :disabled="busy"
                @click="respond(me, myOffer, 'REJECT')"
              >
                暂不接取
              </button>
            </article>
            <div v-else class="hall-empty">
              <span class="status-orbit" style="margin: auto">◎</span>
              <h3>
                {{
                  me?.state === "BUSY"
                    ? "你有一笔服务中的订单"
                    : "正在等待合适的指派"
                }}
              </h3>
              <p>
                {{
                  me?.preference === "HALL"
                    ? "你已选择自主抢单，可切换平台派单参与智能匹配。"
                    : "新订单到达后，平台按接驾效率与服务质量匹配。"
                }}
              </p>
            </div></template
          >
          <template v-else
            ><article class="hall-order" v-for="o in hallOrders" :key="o.id">
              <span class="sim-badge">快车 · 即时出发</span>
              <h3>{{ o.origin.name }} → {{ o.destination.name }}</h3>
              <p>
                预估费用 <b>¥{{ o.estimated_fare }}</b> ·
                {{ (o.service_route.distance_m / 1000).toFixed(1) }} km
              </p>
              <p class="fine">
                接单截止
                {{
                  new Date(o.accept_deadline).toLocaleTimeString("zh-CN", {
                    timeZone: "Asia/Shanghai",
                  })
                }}
              </p>
              <button
                class="orange"
                :disabled="
                  busy || !me || me.state !== 'IDLE' || me.preference !== 'HALL'
                "
                @click="me && respond(me, o, 'ACCEPT')"
              >
                立即抢单
              </button>
            </article>
            <div v-if="!hallOrders.length" class="hall-empty">
              <span class="status-orbit" style="margin: auto">↗</span>
              <h3>暂无可抢订单</h3>
              <p>
                {{
                  me?.preference === "PLATFORM"
                    ? "你当前选择平台派单，切换抢单大厅后可主动接单。"
                    : "新订单将自动出现，无需反复刷新。"
                }}
              </p>
            </div></template
          >
          <div class="driver-links">
            <span>接单后在本页上方继续模拟履约</span
            ><RouterLink to="/driver/income?mode=SIMULATION"
              >模拟收入 →</RouterLink
            ><RouterLink to="/driver/reviews?mode=SIMULATION"
              >模拟评价 →</RouterLink
            >
          </div>
          <button class="outline" :disabled="busy" @click="refresh">
            刷新订单与位置
          </button>
        </section>
        <section class="card ride-map">
          <div class="map-title">
            <div>
              <span class="live-dot"></span><b>{{ scene.city }} · 听单地图</b>
            </div>
            <span class="sim-badge">模拟位置</span>
          </div>
          <TripMap
            :camera-key="`${scene.id}:${active?.id ?? 'IDLE'}`"
            :stops="
              scene.stops.map((p) => ({
                ...p,
                node_id: p.node_id ?? null,
                coord_system: 'GCJ02' as const,
                source: 'PRESET' as const,
              }))
            "
            :drivers="scene.drivers"
            :origin="active?.origin"
            :destination="active?.destination"
            :route="active?.service_route.polyline"
            :auto-load="capabilities?.amap_configured"
          />
          <p class="fine">
            场景车队与乘客端同步。加入即同意使用场景中心作为模拟位置；模拟车队不会自动替你接受订单。
          </p>
        </section>
      </div>
    </template>
    <section v-else-if="!loading" class="card city-welcome">
      <span class="status-orbit">◎</span>
      <h2>加入城市，开启听单</h2>
      <p>
        如需恢复旧场景，可从乘客原订单详情复制场景码。新单从司机工作台接单后选择「模拟运行这单」。
      </p>
    </section>
  </div>
</template>
<style src="../../styles/city-ride.css"></style>
<style scoped>
.driver-city-grid.paired-journey {
  grid-template-columns: 1fr;
}
</style>
