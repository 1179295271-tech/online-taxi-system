<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { isAxiosError } from "axios";
import { cityApi, cities } from "../../api/city";
import { useCity } from "../../composables/useCity";
import { mapPort } from "../../api/map";
import { cancelOrder } from "../../api/order";
import { useAuth } from "../../stores/auth";
import TripMap from "../../components/TripMap.vue";
import CarIcon from "../../components/CarIcon.vue";
import { vehicleTypes } from "../../api/passenger";
import { samePoint } from "../../components/mapGeometry";
import { loadCityQuotes } from "./cityQuotes";
import { currentLocation } from "./currentLocation";
import { passengerNavigationHidden } from "../../composables/passengerNavigation";
import {
  ArrowLeft,
  Search,
  Location,
  Aim,
  Calendar,
  Service,
} from "@element-plus/icons-vue";
import type { Types } from "../../api/http";
import type { MapStop, Point } from "../../types/passenger";

const auth = useAuth();
const { scene, capabilities, active, busy, loading, message, run, refresh } =
  useCity();
const cityName = ref("杭州"),
  count = ref(8),
  stage = ref<"home" | "places" | "cars">("home");
const showCity = ref(false),
  autoStarting = ref(false);
const locationStatus = ref("当前显示所选城市；点击定位按钮可获取当前位置。");
const locationBlocked = ref(false);
const tripMap = ref<InstanceType<typeof TripMap>>();
const locationSession = () => `rider-location-attempt:${auth.user?.id}`;
let alive = true;
onUnmounted(() => {
  alive = false;
});
watch(stage, (value) => (passengerNavigationHidden.value = value !== "home"));
onUnmounted(() => (passengerNavigationHidden.value = false));
const quotes = ref<Awaited<ReturnType<typeof loadCityQuotes>>["items"]>([]);
const quoteFailures = ref<string[]>([]),
  selectedType = ref("");
const now = ref(Date.now());
let clock: ReturnType<typeof setInterval>;
onMounted(() => {
  clock = setInterval(() => (now.value = Date.now()), 1000);
});
onUnmounted(() => clearInterval(clock));
const selected = computed(() =>
  quotes.value.find((q) => q.vehicle.id === selectedType.value),
);
watch(selected, (value) => {
  offer.value = value?.quote;
});
watch(loading, async (value) => {
  if (value) return;
  await nextTick();
  if (!alive || message.value) return;
  autoStarting.value = true;
  if (
    !active.value &&
    !pendingBooking.value &&
    !sessionStorage.getItem(locationSession()) &&
    capabilities.value?.amap_configured
  ) {
    sessionStorage.setItem(locationSession(), "attempted");
    await locate();
  }
  if (!alive) return;
  if (!scene.value) await create(undefined, false);
  if (scene.value && !scene.value.automatic) {
    const updated = await run(() => cityApi.automatic(scene.value!.id, true));
    if (updated && alive) scene.value = updated;
  }
  autoStarting.value = false;
});
const origin = ref<Types["PlaceDTO"]>(),
  destination = ref<Types["PlaceDTO"]>();
const selecting = ref<"起点" | "终点">("终点"),
  keyword = ref("");
const results = ref<MapStop[]>([]),
  offer = ref<Types["QuoteDTO"]>();
const searching = ref(false),
  pendingKey = ref("");
const pendingBooking = ref<{ quote_id: string; key: string }>();
const storageKey = () => `city-booking:${auth.user?.id}:${scene.value?.id}`;
function clearPending() {
  pendingBooking.value = undefined;
  sessionStorage.removeItem(storageKey());
}
watch(active, (value, previous) => {
  if (value) clearPending();
  else if (previous) {
    stage.value = "home";
    quotes.value = [];
    offer.value = undefined;
    destination.value = undefined;
  }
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
  async () => {
    if (!scene.value) return;
    cityName.value = scene.value.city;

    origin.value = scene.value.stops[4];
    try {
      const saved = JSON.parse(
        sessionStorage.getItem(`rider-origin:${scene.value.id}`) ?? "null",
      );
      if (
        saved &&
        saved.coord_system === "GCJ02" &&
        Number.isFinite(saved.longitude) &&
        Number.isFinite(saved.latitude) &&
        typeof saved.name === "string"
      )
        origin.value = saved;
    } catch {
      /* Use the scene centre when no valid saved pickup exists. */
    }
    destination.value = undefined;
    stage.value = "home";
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
  quotes.value = [];
  selectedType.value = "";
});
const expired = computed(
  () => !offer.value || now.value >= Date.parse(offer.value.expires_at),
);
async function create(center?: Point, manual = true) {
  if (pendingBooking.value) return;
  if (manual) sessionStorage.setItem(locationSession(), "manual");
  const result = await run(async () => {
    const name = cityName.value.trim();
    if (!name) throw new Error("请输入城市名称");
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
      mode: "PLATFORM",
      automatic: true,
      seed: 42,
    });
  });
  if (result) {
    scene.value = result;
    offer.value = undefined;
    showCity.value = false;
    if (manual)
      locationStatus.value =
        "已显示手动选择的城市；点击定位按钮可切换到当前位置。";
  }
}
async function locate() {
  if (active.value || pendingBooking.value || busy.value) return;
  locationBlocked.value = false;
  locationStatus.value = "正在获取当前位置，请允许浏览器定位…";
  const result = await run(async () => {
    const located = await currentLocation();
    if (!alive) return;
    const fleet = await cityApi
      .create({
        city: located.city,
        center: located.point,
        drivers: count.value,
        mode: "PLATFORM",
        automatic: true,
        seed: 42,
      })
      .catch((error: unknown) => {
        locationBlocked.value =
          isAxiosError(error) &&
          error.response?.data?.error?.code === "ACTIVE_ORDER_EXISTS";
        throw error;
      });
    return { fleet, located };
  });
  if (!alive) return;
  if (result) {
    const pickup = {
      ...result.located.point,
      name: result.located.name,
      node_id: null,
    };
    sessionStorage.setItem(locationSession(), "located");
    sessionStorage.setItem(
      `rider-origin:${result.fleet.id}`,
      JSON.stringify(pickup),
    );
    scene.value = result.fleet;
    await nextTick();
    origin.value = pickup;
    cityName.value = result.located.city;
    locationStatus.value = `已定位到当前位置${result.located.accuracy > 200 ? "（设备定位较粗略，请核对上车点）" : ""}`;
    showCity.value = false;
    await nextTick();
    tripMap.value?.recenter();
  } else
    locationStatus.value = locationBlocked.value
      ? "账号有未完成行程，暂时保留原城市。请到我的行程查看后重试定位。"
      : message.value || "暂时无法定位，保留原城市，请手动选择或重试。";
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
    !destination.value ||
    samePoint(origin.value, destination.value)
  )
    return;
  stage.value = "cars";
  quotes.value = [];
  quoteFailures.value = [];
  selectedType.value = "";
  const result = await run(async () => {
    const vehicles = (await vehicleTypes()).filter(
      (v) =>
        v.enabled &&
        (scene.value!.vehicle_type_ids?.length
          ? scene.value!.vehicle_type_ids!
          : [scene.value!.vehicle_type_id]
        ).includes(v.id),
    );
    const result = await loadCityQuotes(
      scene.value!.id,
      vehicles,
      origin.value!,
      destination.value!,
    );
    quoteFailures.value = result.failed;
    if (!result.items.length)
      throw new Error(
        result.failed.join("；") || "暂无可用车型报价，请重新选择地点。",
      );
    return result.items;
  });
  if (result) {
    quotes.value = result;
    selectedType.value = result[0].vehicle.id;
    pendingKey.value = crypto.randomUUID();
  }
}
function openPlaces(target: "起点" | "终点" = "终点") {
  if (!active.value && !pendingBooking.value) {
    selecting.value = target;
    stage.value = "places";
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
  if (result) {
    stage.value = "home";
    quotes.value = [];
    offer.value = undefined;
    destination.value = undefined;
    await refresh();
  }
}
const tripStops = computed(() =>
  active.value
    ? { origin: active.value.origin, destination: active.value.destination }
    : { origin: origin.value, destination: destination.value },
);
</script>

<template>
  <div
    class="rider-shell"
    :class="{ 'choosing-cars': stage === 'cars' && !active }"
  >
    <header class="rider-top">
      <div class="rider-brand">
        <span class="brand-mark">同</span><b>同途出行</b
        ><small>每一次出发，都有回应</small>
      </div>
      <RouterLink to="/passenger/me" class="rider-user"
        >{{ auth.user?.display_name }} <span>›</span></RouterLink
      >
    </header>
    <div class="rider-map-area">
      <div class="map-city-row">
        <button
          class="city-pill"
          :disabled="busy || !!active || !!pendingBooking"
          @click="showCity = !showCity"
        >
          {{ scene?.city || cityName }} <span>⌄</span></button
        ><span class="nearby-pill"><i></i>{{ idle }} 辆空闲车辆在附近</span>
      </div>
      <div class="rider-map" v-if="scene">
        <TripMap
          ref="tripMap"
          immersive
          :origin="tripStops.origin"
          :destination="tripStops.destination"
          :route="active?.service_route.polyline ?? offer?.route.polyline"
          :stops="shownStops"
          :drivers="scene.drivers"
          :auto-load="capabilities?.amap_configured"
          :selecting="stage === 'places' ? selecting : undefined"
          @pick="pick"
          @point="mapPick"
        />
      </div>
      <div class="map-loading" v-else>
        <Location />
        <h2>
          {{
            loading || autoStarting ? "正在加载附近车辆…" : "选择城市，开启出行"
          }}
        </h2>
        <button v-if="!loading && !autoStarting" @click="create()">
          重新加载
        </button>
      </div>
      <div class="map-action-stack">
        <button
          title="定位我的城市"
          aria-label="定位我的城市"
          :disabled="busy || !!active || !!pendingBooking"
          @click="locate"
        >
          <Aim /></button
        ><RouterLink title="安全中心" to="/passenger/contacts"
          ><Service
        /></RouterLink>
      </div>
      <span class="map-data-note">{{
        capabilities?.amap_configured
          ? "高德底图 · 模拟车队"
          : "高德未配置 · 当前为模拟示意图"
      }}</span>
      <span class="location-status" v-if="locationStatus" role="status">
        {{ locationStatus }}
        <RouterLink v-if="locationBlocked" to="/passenger/history"
          >查看我的行程 ›</RouterLink
        >
      </span>
    </div>
    <div class="city-dialog" v-if="showCity">
      <h3>选择出发城市</h3>
      <form @submit.prevent="create()">
        <input
          v-model="cityName"
          placeholder="输入城市名称"
          aria-label="选择城市"
        /><button class="ride-solid" :disabled="busy">切换城市</button>
      </form>
      <div>
        <button
          v-for="city in cities"
          :key="city.name"
          :disabled="busy"
          @click="
            cityName = city.name;
            create();
          "
        >
          {{ city.name }}
        </button>
      </div>
      <button class="text-muted" @click="showCity = false">关闭</button>
    </div>
    <div class="rider-notice" v-if="message" role="alert">
      {{ message }}<button @click="refresh">刷新</button>
    </div>
    <div
      class="booking-recovery"
      v-if="pendingBooking && !active"
      role="status"
    >
      上次叫车结果未确认。<button :disabled="busy" @click="book">
        恢复叫车结果
      </button>
    </div>
    <section class="rider-sheet" v-if="scene">
      <div class="sheet-handle"></div>
      <template v-if="active">
        <div class="sheet-title">
          <h2>{{ active.display_status }}</h2>
          <RouterLink :to="'/passenger/orders/' + active.id"
            >订单详情 ›</RouterLink
          >
        </div>
        <div class="driver-matched">
          <span class="match-avatar">{{
            active.driver?.display_name[0] || "…"
          }}</span>
          <div>
            <h3>
              {{
                active.driver
                  ? active.driver.display_name + " 已接单"
                  : active.status === "OFFERED"
                    ? "正在等待司机应答"
                    : "正在为你寻找附近车辆"
              }}
            </h3>
            <p>{{ active.vehicle?.plate_no || "匹配合适的司机，请稍候" }}</p>
          </div>
        </div>
        <div class="active-route">
          <span><i class="point-green"></i>{{ active.origin.name }}</span
          ><span
            ><i class="point-orange"></i>{{ active.destination.name }}</span
          >
        </div>
        <div class="active-footer">
          <span
            >预估价 <b>¥{{ active.estimated_fare }}</b></span
          ><button
            v-if="
              ['DISPATCHING', 'OFFERED', 'ACCEPTED', 'ARRIVED'].includes(
                active.status,
              )
            "
            :disabled="busy"
            @click="cancel"
          >
            取消叫车</button
          ><RouterLink :to="'/passenger/orders/' + active.id" class="ride-solid"
            >查看行程</RouterLink
          >
        </div>
      </template>
      <template v-else-if="stage === 'home'">
        <div class="home-intro">
          <span>现在出发</span><b>你好，今天想去哪里？</b>
        </div>
        <button
          class="pickup-line"
          :disabled="!!pendingBooking"
          @click="openPlaces('起点')"
        >
          <i class="point-green"></i>从
          <b>{{ origin?.name || "选择上车点" }}</b> 上车 <span>›</span>
        </button>
        <button
          class="destination-search"
          :disabled="!!pendingBooking"
          @click="openPlaces('终点')"
        >
          <Search /><span>输入目的地</span><i>›</i>
        </button>
        <div class="home-shortcuts">
          <RouterLink to="/passenger/reservation"
            ><Calendar />预约用车</RouterLink
          ><RouterLink to="/passenger/history"><Location />我的行程</RouterLink
          ><RouterLink to="/passenger/after-sales"
            ><Service />客服与售后</RouterLink
          >
        </div>
      </template>
      <template v-else-if="stage === 'places'">
        <div class="sheet-title">
          <button class="back-link" :disabled="busy" @click="stage = 'home'">
            <ArrowLeft />返回
          </button>
          <h2>你要去哪里</h2>
          <span>{{ scene.city }}</span>
        </div>
        <div class="address-fields">
          <label
            :class="{ focused: selecting === '起点' }"
            @click="selecting = '起点'"
            ><i class="point-green"></i
            ><select
              v-model="origin"
              aria-label="上车地点"
              :disabled="busy || !!pendingBooking"
            >
              <option
                v-if="
                  origin &&
                  !scene.stops.some((s) => s.node_id === origin?.node_id)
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
          ><label
            :class="{ focused: selecting === '终点' }"
            @click="selecting = '终点'"
            ><i class="point-orange"></i
            ><select
              v-model="destination"
              aria-label="目的地"
              :disabled="busy || !!pendingBooking"
            >
              <option :value="undefined" disabled>你要去哪里</option>
              <option
                v-if="
                  destination &&
                  !scene.stops.some((s) => s.node_id === destination?.node_id)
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
        </div>
        <form class="rider-address-search" @submit.prevent="search">
          <Search /><input
            v-model="keyword"
            aria-label="搜索城市地址"
            :placeholder="'搜索' + selecting + '：地址、商圈、车站'"
          /><button :disabled="busy || searching || !keyword.trim()">
            搜索
          </button>
        </form>
        <div class="suggested-places">
          <template v-if="results.length"
            ><button
              v-for="p in results"
              :key="p.name + p.longitude"
              @click="pick(p)"
            >
              <Location />
              <div>
                <b>{{ p.name }}</b
                ><small>{{ p.address }}</small>
              </div>
              <span>选择</span>
            </button></template
          ><template v-else
            ><span class="place-note">{{
              capabilities?.amap_configured
                ? "推荐上车点，也可在地图点选"
                : "附近模拟站点 · 配置高德后可搜索真实地址"
            }}</span
            ><button
              v-for="p in shownStops
                .filter((p) => p.name !== origin?.name)
                .slice(0, 4)"
              :key="p.name"
              @click="pick(p)"
            >
              <Location />
              <div>
                <b>{{ p.name }}</b
                ><small>{{ scene.city }} · 演示站点</small>
              </div>
              <span>›</span>
            </button></template
          >
        </div>
        <button
          class="ride-solid full"
          :disabled="
            busy ||
            !!pendingBooking ||
            !origin ||
            !destination ||
            samePoint(origin, destination)
          "
          @click="quote"
        >
          查看车型和优惠价
        </button>
      </template>
      <template v-else>
        <div class="sheet-title">
          <button
            class="back-link"
            :disabled="busy || !!pendingBooking"
            @click="stage = 'places'"
          >
            <ArrowLeft />修改行程</button
          ><span>{{
            offer
              ? (offer.route.distance_m / 1000).toFixed(1) +
                " 公里 · 约 " +
                Math.ceil((offer.service_eta.duration_s ?? 0) / 60) +
                " 分钟"
              : "正在计算行程"
          }}</span>
        </div>
        <div class="compact-route">
          <span><i class="point-green"></i>{{ origin?.name }}</span
          ><span>→</span
          ><span><i class="point-orange"></i>{{ destination?.name }}</span>
        </div>
        <div class="cars-intro">
          <b>{{ idle ? "附近有车，为你推荐" : "选择适合你的车型" }}</b
          ><small>展示价格已计入可用优惠</small>
        </div>
        <p v-if="busy && !quotes.length" role="status" class="price-loading">
          正在查询各车型、路线与可用优惠…
        </p>
        <p v-if="quoteFailures.length" class="price-warning" role="status">
          {{ quoteFailures.join("；") }}
          <button :disabled="busy" @click="quote">重试报价</button>
        </p>
        <div class="vehicle-choices" role="radiogroup" aria-label="选择车型">
          <button
            v-for="(item, i) in quotes"
            :key="item.vehicle.id"
            :class="{ chosen: selectedType === item.vehicle.id }"
            :disabled="busy || !!pendingBooking"
            role="radio"
            :aria-checked="selectedType === item.vehicle.id"
            @click="selectedType = item.vehicle.id"
          >
            <CarIcon :color="['#d9dfe5', '#8c91a2', '#68778a'][i % 3]" />
            <div class="vehicle-info">
              <b>{{
                item.vehicle.code === "DEMO" ? "同途快车" : item.vehicle.name
              }}</b
              ><small
                >{{
                  scene.drivers.filter(
                    (d) =>
                      d.vehicle_type_id === item.vehicle.id &&
                      d.state === "IDLE",
                  ).length
                }}
                辆空闲 ·
                {{
                  item.vehicle.code === "CITY_SIX"
                    ? "宽敞六座"
                    : item.vehicle.code === "CITY_COMFORT"
                      ? "舒适出行"
                      : "经济实惠"
                }}</small
              ><em v-if="i === 0">价格优选</em>
            </div>
            <div class="vehicle-price">
              <span
                >预估 <strong>¥{{ item.quote.fare.total }}</strong></span
              ><small v-if="Number(item.quote.fare.discount) > 0"
                ><del
                  >¥{{
                    (
                      Number(item.quote.fare.total) +
                      Number(item.quote.fare.discount)
                    ).toFixed(2)
                  }}</del
                >
                已优惠 ¥{{ item.quote.fare.discount }}</small
              ><small v-else>当前暂无可用优惠</small>
            </div>
            <span class="car-radio">{{
              selectedType === item.vehicle.id ? "✓" : ""
            }}</span>
          </button>
        </div>
        <div class="coupon-applied" v-if="selected?.coupon">
          <span>券</span>
          <div>
            <b>{{ selected.coupon.name }}</b
            ><small
              >已自动选用，预估价已减 ¥{{ selected.quote.fare.discount }}</small
            >
          </div>
          <em>已计入</em>
        </div>
        <details v-if="offer" class="rider-fare-detail">
          <summary>费用明细与价格说明</summary>
          <dl>
            <dt>起步费</dt>
            <dd>¥{{ offer.fare.base }}</dd>
            <dt>里程费</dt>
            <dd>¥{{ offer.fare.distance }}</dd>
            <dt>时长费</dt>
            <dd>¥{{ offer.fare.duration }}</dd>
            <dt>优惠抵扣</dt>
            <dd>−¥{{ offer.fare.discount }}</dd>
            <dt>预估合计</dt>
            <dd>¥{{ offer.fare.total }}</dd>
          </dl>
          <p>
            最终费用按实际行程结算。当前道路与车辆为教学模拟，底图来源单独标识。
          </p>
        </details>
        <div class="booking-bottom">
          <div>
            <small>{{ expired ? "报价已过期" : "含优惠预估价" }}</small
            ><strong>{{ offer ? "¥" + offer.fare.total : "—" }}</strong>
          </div>
          <button
            v-if="expired && quotes.length"
            class="ride-solid"
            :disabled="busy || !!pendingBooking"
            @click="quote"
          >
            重新获取价格</button
          ><button
            v-else
            class="ride-solid"
            :disabled="busy || !offer || !!pendingBooking"
            @click="book"
          >
            {{ busy ? "正在呼叫…" : "立即打车" }}
          </button>
        </div>
      </template>
    </section>
  </div>
</template>
<style src="../../styles/rider.css"></style>
