<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { isAxiosError } from "axios";
import { cityApi, cities } from "../../api/city";
import { useCity } from "../../composables/useCity";
import { mapPort } from "../../api/map";
import { cancelOrder } from "../../api/order";
import { useAuth } from "../../stores/auth";
import TripMap from "../../components/TripMap.vue";
import QuoteCard from "./QuoteCard.vue";
import type { Types } from "../../api/http";
import type { MapStop, Point } from "../../types/passenger";

const auth = useAuth();
const {
  scene,
  capabilities,
  active,
  busy,
  loading,
  message,
  run,
  refresh,
  respond,
} = useCity();
const cityName = ref("杭州"),
  count = ref(8),
  mode = ref<"PLATFORM" | "HALL">("PLATFORM");
const origin = ref<Types["PlaceDTO"]>(),
  destination = ref<Types["PlaceDTO"]>();
const selecting = ref<"起点" | "终点">("终点"),
  keyword = ref("");
const results = ref<MapStop[]>([]),
  offer = ref<Types["QuoteDTO"]>();
const quoteAt = ref(0),
  searching = ref(false),
  pendingKey = ref("");
const pendingBooking = ref<{ quote_id: string; key: string }>();
const storageKey = () => `city-booking:${auth.user?.id}:${scene.value?.id}`;
function clearPending() {
  pendingBooking.value = undefined;
  sessionStorage.removeItem(storageKey());
}
watch(active, (value) => {
  if (value) clearPending();
});
const shownStops = computed<MapStop[]>(() =>
  (scene.value?.stops.slice(0, 9) ?? []).map((p) => ({
    ...p,
    node_id: p.node_id ?? null,
    coord_system: "GCJ02" as const,
    source: "PRESET",
  })),
);
const idle = computed(
  () => scene.value?.drivers.filter((d) => d.state === "IDLE").length ?? 0,
);
watch(
  () => scene.value?.id,
  () => {
    if (!scene.value) return;
    cityName.value = scene.value.city;
    mode.value = scene.value.mode;
    origin.value = scene.value.stops[4];
    destination.value = scene.value.stops[2];
    try {
      const pending = JSON.parse(
        sessionStorage.getItem(storageKey()) ?? "null",
      );
      pendingBooking.value =
        pending &&
        typeof pending.key === "string" &&
        typeof pending.quote_id === "string"
          ? pending
          : undefined;
      if (active.value) clearPending();
    } catch {
      clearPending();
    }
  },
);
watch([origin, destination], () => {
  offer.value = undefined;
  pendingKey.value = "";
});
const expired = computed(
  () => !offer.value || quoteAt.value + 120000 < Date.now(),
);
async function copyCode() {
  if (scene.value) {
    try {
      await navigator.clipboard.writeText(scene.value.id);
    } catch {
      message.value = "复制失败，请手动复制场景码。";
    }
  }
}
async function create(center?: Point) {
  if (pendingBooking.value) return;
  const result = await run(async () => {
    const name = cityName.value.trim();
    const known = cities.find((c) => c.name === name || c.name + "市" === name);
    const point = center ?? known ?? (await cityApi.resolve(name));
    return cityApi.create({
      city: name || "当前位置",
      center: {
        longitude: point.longitude,
        latitude: point.latitude,
        coord_system: "GCJ02",
      },
      drivers: count.value,
      mode: mode.value,
      seed: 42,
    });
  });
  if (result) {
    scene.value = result;
    offer.value = undefined;
  }
}
async function locate() {
  const result = await run(async () =>
    mapPort.reverse_geocode(await mapPort.locate()),
  );
  if (result) {
    cityName.value = result.address?.includes("市")
      ? result.address.split("市")[0] + "市"
      : "当前位置";
    await create(result);
  }
}
async function changeMode(next: "PLATFORM" | "HALL") {
  if (pendingBooking.value) return;
  if (!scene.value) {
    mode.value = next;
    return;
  }
  const result = await run(() => cityApi.mode(scene.value!.id, next));
  if (result) {
    scene.value = result;
    mode.value = next;
    offer.value = undefined;
  }
}
function pick(p: Types["PlaceDTO"]) {
  if (active.value || pendingBooking.value) return;
  if (selecting.value === "起点") {
    origin.value = p;
    selecting.value = "终点";
  } else destination.value = p;
  results.value = [];
  keyword.value = "";
}
async function mapPick(point: Point) {
  if (capabilities.value?.amap_configured) {
    const place = await run(() => mapPort.reverse_geocode(point));
    if (place)
      pick({
        ...point,
        name: place.address?.slice(0, 100) || "地图选点",
        node_id: null,
      });
  } else pick({ ...point, name: "地图选点", node_id: null });
}
async function search() {
  if (!keyword.value.trim()) return;
  searching.value = true;
  const result = await run(() =>
    mapPort.search(keyword.value, scene.value?.city ?? cityName.value),
  );
  if (result) results.value = result;
  searching.value = false;
}
async function quote() {
  if (
    pendingBooking.value ||
    !scene.value ||
    !origin.value ||
    !destination.value
  )
    return;
  const result = await run(() =>
    cityApi.quote(scene.value!.id, {
      origin: origin.value!,
      destination: destination.value!,
      vehicle_type_id: scene.value!.vehicle_type_id,
      departure_at: new Date().toISOString(),
      promotion_version_id: null,
    }),
  );
  if (result) {
    offer.value = result;
    quoteAt.value = Date.now();
    pendingKey.value = crypto.randomUUID();
  }
}
async function book() {
  if (!scene.value || (!offer.value && !pendingBooking.value)) return;
  if (
    !pendingBooking.value &&
    Date.now() >= Date.parse(offer.value!.expires_at)
  ) {
    offer.value = undefined;
    message.value = "报价已过期，请重新获取并确认。";
    return;
  }
  const pending = pendingBooking.value ?? {
    quote_id: offer.value!.quote_id,
    key: pendingKey.value,
  };
  pendingBooking.value = pending;
  sessionStorage.setItem(storageKey(), JSON.stringify(pending));
  const result = await run(async () => {
    try {
      return await cityApi.book(
        scene.value!.id,
        { quote_id: pending.quote_id, type: "IMMEDIATE", appointment_at: null },
        pending.key,
      );
    } catch (error) {
      if (isAxiosError(error) && error.response && error.response.status < 500)
        clearPending();
      throw error;
    }
  });
  if (result) {
    clearPending();
    offer.value = undefined;
    await refresh();
  }
}
async function cancel() {
  if (!active.value) return;
  const result = await run(() =>
    cancelOrder(
      active.value!.id,
      {
        expected_version: active.value!.version,
        reason: "乘客取消城市模拟行程",
      },
      crypto.randomUUID(),
    ),
  );
  if (result) await refresh();
}
const tripStops = computed(() =>
  active.value
    ? { origin: active.value.origin, destination: active.value.destination }
    : { origin: origin.value, destination: destination.value },
);
</script>

<template>
  <div class="ride-experience">
    <div class="ride-heading">
      <div>
        <span class="eyebrow">同途出行 · 城市出行</span>
        <h1>{{ auth.user?.display_name }}，今天想去哪里？</h1>
        <p>选择目的地，让附近的司机来接你。</p>
      </div>
      <RouterLink to="/passenger/reservation" class="outline"
        >预约用车 ↗</RouterLink
      >
    </div>
    <div class="city-toolbar">
      <label
        >当前城市
        <input
          v-model="cityName"
          list="city-options"
          placeholder="输入任意城市"
          :disabled="!!active || !!pendingBooking"
          aria-label="选择城市"
      /></label>
      <datalist id="city-options">
        <option v-for="c in cities" :key="c.name" :value="c.name" />
      </datalist>
      <label
        >模拟司机
        <select
          v-model.number="count"
          :disabled="!!active || !!pendingBooking"
          aria-label="模拟司机数量"
        >
          <option v-for="n in [4, 8, 12, 16, 20]" :key="n">{{ n }}</option>
        </select></label
      >
      <button
        class="orange"
        :disabled="busy || loading || !!active || !!pendingBooking"
        @click="create()"
      >
        {{ scene ? "应用城市与车队" : "开启城市出行" }}
      </button>
      <button
        class="outline"
        :disabled="busy || !!active || !!pendingBooking"
        @click="locate"
      >
        ◎ 定位我的城市
      </button>
      <span class="sim-badge">模拟车队 · 真实订单流程</span>
    </div>
    <p v-if="loading" role="status">正在恢复城市与行程…</p>
    <p v-if="pendingBooking && !active" class="ride-message" role="status">
      上次叫车结果尚未确认，请使用原请求恢复。<button
        :disabled="busy"
        @click="book"
      >
        恢复叫车结果
      </button>
    </p>
    <p v-if="message" role="alert" class="ride-message">
      {{ message }} <button @click="refresh">刷新状态</button>
    </p>
    <p v-if="capabilities && !capabilities.amap_configured" class="map-notice">
      {{ capabilities.message }}
    </p>
    <div v-if="scene" class="ride-grid">
      <section class="ride-booking card">
        <div class="ride-tabs">
          <button
            :class="{ selected: scene.mode === 'PLATFORM' }"
            :disabled="busy || !!active || !!pendingBooking"
            @click="changeMode('PLATFORM')"
          >
            智能派单</button
          ><button
            :class="{ selected: scene.mode === 'HALL' }"
            :disabled="busy || !!active || !!pendingBooking"
            @click="changeMode('HALL')"
          >
            大厅抢单
          </button>
        </div>
        <div class="booking-title">
          <h2>{{ active ? active.display_status : "快车 · 现在出发" }}</h2>
          <span>{{ idle }} 辆空闲</span>
        </div>
        <template v-if="!active">
          <label class="place-field"
            ><i class="dot green"></i><span>从哪里出发</span
            ><select v-model="origin" aria-label="上车地点">
              <option
                v-if="
                  origin &&
                  !scene.stops.some((p) => p.node_id === origin?.node_id)
                "
                :value="origin"
              >
                {{ origin.name }}
              </option>
              <option
                v-for="p in scene.stops"
                :key="p.node_id ?? p.name"
                :value="p"
              >
                {{ p.name }}
              </option>
            </select></label
          >
          <label class="place-field"
            ><i class="dot orange-dot"></i><span>你要去哪里</span
            ><select v-model="destination" aria-label="目的地">
              <option
                v-if="
                  destination &&
                  !scene.stops.some((p) => p.node_id === destination?.node_id)
                "
                :value="destination"
              >
                {{ destination.name }}
              </option>
              <option
                v-for="p in scene.stops"
                :key="p.node_id ?? p.name"
                :value="p"
              >
                {{ p.name }}
              </option>
            </select></label
          >
          <div class="search-target">
            <button
              :class="{ selected: selecting === '起点' }"
              @click="selecting = '起点'"
            >
              选择上车点</button
            ><button
              :class="{ selected: selecting === '终点' }"
              @click="selecting = '终点'"
            >
              选择目的地
            </button>
          </div>
          <form class="address-search" @submit.prevent="search">
            <input
              v-model="keyword"
              placeholder="搜索地址、商圈、车站"
              aria-label="搜索城市地址"
            /><button :disabled="busy || searching || !keyword.trim()">
              搜索
            </button>
          </form>
          <div class="address-results" v-if="results.length">
            <button
              v-for="p in results"
              :key="p.name + p.longitude"
              @click="pick(p)"
            >
              <b>{{ p.name }}</b
              ><small>{{ p.address }}</small>
            </button>
          </div>
          <div class="service-card">
            <span class="car-illustration">▰</span>
            <div><b>同途快车</b><small>舒适出行 · 附近车队接驾</small></div>
            <strong>{{ offer ? "¥" + offer.fare.total : "按行程计价" }}</strong>
          </div>
          <QuoteCard v-if="offer" :offer="offer" :expired="expired" />
          <button
            v-if="!offer"
            class="orange call-button"
            :disabled="
              busy || !origin || !destination || origin === destination
            "
            @click="quote"
          >
            {{ busy ? "正在计算路线…" : "确认路线与预估费用" }}
          </button>
          <button
            v-else
            class="orange call-button"
            :disabled="busy"
            @click="book"
          >
            {{ busy ? "呼叫中…" : "确认并呼叫快车" }}
          </button>
          <p class="fine">
            {{
              scene.mode === "PLATFORM"
                ? "平台综合接驾距离、时间、评分与工作负载匹配司机，司机确认后才算接单成功。"
                : "订单进入司机大厅，由司机主动抢单；平台校验资格和占用后锁定订单。"
            }}
          </p>
        </template>
        <template v-else>
          <div class="trip-route">
            <p><i class="dot green"></i>{{ active.origin.name }}</p>
            <p><i class="dot orange-dot"></i>{{ active.destination.name }}</p>
          </div>
          <div class="match-status">
            <span class="status-orbit">{{
              active.status === "OFFERED" ? "↗" : active.driver ? "✓" : "◎"
            }}</span>
            <h3>
              {{
                active.status === "OFFERED"
                  ? "已为你找到合适司机"
                  : active.driver
                    ? active.driver.display_name + " 已接单"
                    : "正在寻找附近司机"
              }}
            </h3>
            <p>
              {{
                active.status === "OFFERED"
                  ? "等待司机接受；拒绝或超时后自动重新匹配。"
                  : active.driver
                    ? active.vehicle?.plate_no
                    : scene.mode === "HALL"
                      ? "司机可以在抢单大厅看到本单。"
                      : "正在运行加权匈牙利匹配。"
              }}
            </p>
          </div>
          <div class="fare-row">
            <span>预估费用</span><b>¥{{ active.estimated_fare }}</b>
          </div>
          <RouterLink
            class="orange call-button"
            :to="'/passenger/orders/' + active.id"
            >查看行程详情</RouterLink
          >
          <button
            v-if="
              ['DISPATCHING', 'OFFERED', 'ACCEPTED', 'ARRIVED'].includes(
                active.status,
              )
            "
            class="cancel-ride"
            :disabled="busy"
            @click="cancel"
          >
            取消本次叫车
          </button>
        </template>
        <div class="booking-links">
          <RouterLink to="/passenger/history">我的行程 →</RouterLink
          ><RouterLink to="/passenger/contacts">安全联系人 →</RouterLink>
        </div>
      </section>
      <section class="ride-map card">
        <div class="map-title">
          <div>
            <span class="live-dot"></span><b>{{ scene.city }} · 附近车辆</b
            ><small>{{ scene.drivers.length }} 名司机 / 每 4 秒同步</small>
          </div>
          <span class="sim-badge">{{
            scene.mode === "PLATFORM" ? "平台智能调度" : "司机自主抢单"
          }}</span>
        </div>
        <TripMap
          :origin="tripStops.origin"
          :destination="tripStops.destination"
          :stops="shownStops"
          :route="active?.service_route.polyline ?? offer?.route.polyline"
          :drivers="scene.drivers"
          :auto-load="capabilities?.amap_configured"
          :selecting="active ? undefined : selecting"
          @pick="pick"
          @point="mapPick"
        />
        <div class="map-legend">
          <span>▰ 空闲车辆</span><span class="orange-text">▰ 等待应答</span
          ><span class="green-text">▰ 服务中</span
          ><span>道路与车辆为教学模拟</span>
        </div>
      </section>
      <section class="fleet-panel card">
        <div class="section-title">
          <div>
            <span class="eyebrow">SIMULATOR</span>
            <h2>司机模拟控制台</h2>
          </div>
          <span>{{ scene.drivers.length }} 名司机</span>
        </div>
        <p class="fine">
          在这里扮演模拟司机接受、拒绝或抢单；也可复制场景码，让司机账号加入同一城市。
        </p>
        <div class="scene-code">
          <span>场景码</span><code>{{ scene.id }}</code
          ><button @click="copyCode">复制</button>
        </div>
        <div class="driver-cards">
          <article
            v-for="d in scene.drivers"
            :key="d.id"
            :class="{ highlighted: d.state === 'OFFERED' }"
          >
            <div class="driver-top">
              <span class="driver-avatar">{{ d.name[0] }}</span>
              <div>
                <b>{{ d.name }}</b
                ><small
                  >★ {{ d.rating.toFixed(2) }} ·
                  {{ d.simulated ? "模拟司机" : "已加入司机" }}</small
                >
              </div>
              <span class="driver-state" :class="d.state.toLowerCase()">{{
                {
                  IDLE: "空闲",
                  OFFERED: "待应答",
                  BUSY: "服务中",
                  OFFLINE: "离线",
                }[d.state]
              }}</span>
            </div>
            <p v-if="d.pickup_s != null" class="pickup-metric">
              接驾 {{ Math.ceil(d.pickup_s / 60) }} 分钟 ·
              {{ ((d.pickup_m ?? 0) / 1000).toFixed(1) }} km
              <small>匹配成本 {{ d.cost?.toFixed(4) }}</small>
            </p>
            <div class="driver-actions" v-if="active && d.controllable">
              <template v-if="d.state === 'OFFERED' && d.order_id === active.id"
                ><button
                  class="orange"
                  :disabled="busy"
                  @click="respond(d, active, 'ACCEPT')"
                >
                  接受指派</button
                ><button
                  class="outline"
                  :disabled="busy"
                  @click="respond(d, active, 'REJECT')"
                >
                  拒绝
                </button></template
              ><button
                v-else-if="
                  scene.mode === 'HALL' &&
                  active.status === 'DISPATCHING' &&
                  d.state === 'IDLE'
                "
                class="orange"
                :disabled="busy"
                @click="respond(d, active, 'ACCEPT')"
              >
                模拟司机抢单
              </button>
            </div>
          </article>
        </div>
      </section>
      <section class="dispatch-log card">
        <div class="section-title">
          <div>
            <span class="eyebrow">DISPATCH LIVE</span>
            <h2>调度动态</h2>
          </div>
          <span class="live-pill">实时</span>
        </div>
        <div class="algorithm-note">
          <b>加权匈牙利匹配</b>
          <p>接驾距离 30% · 接驾时间 40%<br />服务评分 15% · 工作负载 15%</p>
        </div>
        <ol>
          <li
            v-for="(event, i) in [...scene.trace].reverse().slice(0, 8)"
            :key="i"
          >
            <small>{{
              new Date(event.at).toLocaleTimeString("zh-CN", {
                timeZone: "Asia/Shanghai",
              })
            }}</small
            ><b>{{ event.title }}</b>
            <p>{{ event.detail }}</p>
          </li>
        </ol>
        <p class="fine">
          底图来自高德服务；教学道路、位置与 ETA
          均为模拟，不能作为真实运营结果。
        </p>
      </section>
    </div>
    <section v-else-if="!loading" class="city-welcome card">
      <span class="status-orbit">↗</span>
      <h2>让城市里的每一次出发，都有回应</h2>
      <p>选择一个城市，设置 4–20 名司机，开启可交互的叫车与调度体验。</p>
      <button class="orange" :disabled="busy" @click="create()">
        在{{ cityName }}创建车队
      </button>
    </section>
  </div>
</template>

<style src="../../styles/city-ride.css"></style>
