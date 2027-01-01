<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { isAxiosError } from "axios";
import { cityApi, cities } from "../../api/city";
import { useCity } from "../../composables/useCity";
import { mapPort } from "../../api/map";
import { cancelOrder } from "../../api/order";
import { useAuth } from "../../stores/auth";
import TripMap from "../../components/TripMap.vue";
import SavedPlaces from "../../components/SavedPlaces.vue";
import LiveTrip from "../../components/LiveTrip.vue";
import CarIcon from "../../components/CarIcon.vue";
import { vehicleTypes } from "../../api/passenger";
import { samePoint } from "../../components/mapGeometry";
import { loadCityQuotes, rideQuote } from "./cityQuotes";
import { businessTime, etaDisplay, reservationMessage } from "./trip";
import { currentLocation } from "./currentLocation";
import { passengerNavigationHidden } from "../../composables/passengerNavigation";
import {
  ArrowLeft,
  Search,
  Location,
  Aim,
  Service,
} from "@element-plus/icons-vue";
import type { Types } from "../../api/http";
import type { MapStop, Point } from "../../types/passenger";

import { useRouter } from "vue-router";
import { useNearbyVehicles } from "../../composables/nearbyVehicles";
import ActiveTripNotice from "../../components/ActiveTripNotice.vue";
import QuoteCard from "./QuoteCard.vue";
import CouponList from "./CouponList.vue";
import { useQuery } from "./useQuery";
import { useQuote, quoteChange } from "./useQuote";
import { useBooking } from "./useBooking";

const props = defineProps<{ simulation: boolean; reservation: boolean }>();
const router = useRouter();
const auth = useAuth();
const realQuote = useQuote("AMAP");
const realBooking = useBooking(realQuote, () =>
  !props.simulation && auth.user?.role === "PASSENGER"
    ? auth.user.id
    : undefined,
);
const departure = ref("");
const validation = ref("");
const preferences = new Map<string, string>();
let tripRevision = 0;
const placeDetails = new Map<string, string>();
function placeKey(p: Types["PlaceDTO"]) {
  return [p.longitude, p.latitude, p.name].join("|");
}
function describePlace(place: Types["PlaceDTO"]) {
  const source = placeDetails.get(placeKey(place)) ?? "已确认";
  return (
    source +
    " · GCJ02 " +
    place.longitude.toFixed(5) +
    ", " +
    place.latitude.toFixed(5)
  );
}
const realCenter = ref<Point>({ ...cities[0], coord_system: "GCJ02" });
const cityInput = ref("");
const {
  scene,
  capabilities,
  active,
  busy: working,
  loading,
  message,
  run,
  refresh,
} = useCity(props.simulation);
const busy = computed(() => working.value || realBooking.busy.value);
const cityName = ref("杭州"),
  count = ref(0),
  stage = ref<"home" | "places" | "cars">("home");
const showCity = ref(false),
  autoStarting = ref(false);
const locationStatus = ref("");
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
  if (value || !props.simulation) return;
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
  autoStarting.value = false;
});
const origin = ref<Types["PlaceDTO"]>(),
  destination = ref<Types["PlaceDTO"]>();
const selecting = ref<"起点" | "终点">("终点"),
  keyword = ref("");
const results = ref<MapStop[]>([]),
  offer = ref<Types["QuoteDTO"]>();
const originText = ref(""),
  destinationText = ref(""),
  placeMessage = ref(""),
  mapSelecting = ref(false);
let searchSequence = 0;
let searchTimer: ReturnType<typeof setTimeout>;
let pointSequence = 0;
onUnmounted(() => {
  clearTimeout(searchTimer);
  searchSequence++;
  pointSequence++;
});
watch(origin, (p) => {
  originText.value = p?.name ?? "";
});
watch(destination, (p) => {
  destinationText.value = p?.name ?? "";
});
const searching = ref(false),
  pendingKey = ref("");
const pendingBooking = ref<{ quote_id: string; key: string }>();
const unresolved = computed(() =>
  props.simulation ? !!pendingBooking.value : !!realBooking.pending.value,
);
const nearby = useNearbyVehicles(() =>
  props.simulation ? undefined : origin.value,
);
const reference = useQuery(() =>
  mapPort.reference_driving(origin.value!, destination.value!),
);
const longitude = ref<number | "">(""),
  latitude = ref<number | "">("");
function manualPoint() {
  if (longitude.value === "" || latitude.value === "") return;
  pick(
    {
      name: "手选地点 " + longitude.value + ", " + latitude.value,
      longitude: longitude.value,
      latitude: latitude.value,
      coord_system: "GCJ02",
      node_id: null,
    },
    selecting.value,
    "手动输入",
  );
  longitude.value = latitude.value = "";
}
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
function supplyLabel(vehicleId: string) {
  const fleet = props.simulation
    ? scene.value?.drivers.filter((d) => d.state === "IDLE")
    : nearby.data.value?.vehicles;
  if (!fleet) return "运力待更新";
  return (
    fleet.filter((d) => d.vehicle_type_id === vehicleId).length + " 辆空闲"
  );
}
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
watch([origin, destination, departure, () => props.reservation], () => {
  tripRevision++;
  reference.reset();
  preferences.clear();
  validation.value = "";
  realQuote.reset();
  if (stage.value === "cars") stage.value = "places";
  offer.value = undefined;
  pendingKey.value = "";
  quotes.value = [];
  selectedType.value = "";
});
const expired = computed(
  () => !offer.value || now.value >= Date.parse(offer.value.expires_at),
);
async function create(center?: Point, manual = true) {
  if (unresolved.value || busy.value || active.value) return;
  const name = (manual ? cityInput.value : cityName.value).trim();
  if (!name) {
    message.value = "请输入城市名称";
    return;
  }
  if (!props.simulation) {
    const known = cities.find((c) => c.name === name || c.name + "市" === name);
    const result = await run(
      async () => known ?? (await mapPort.search(name, name))[0],
    );
    if (!result) {
      message.value ||= "未找到城市，请输入完整名称";
      return;
    }
    realCenter.value = {
      longitude: result.longitude,
      latitude: result.latitude,
      coord_system: "GCJ02",
    };
    cityName.value = name;
    origin.value = destination.value = undefined;
    originText.value = destinationText.value = "";
    focusPlace("起点");
    stage.value = "home";
    showCity.value = false;
    locationStatus.value = "";
    return;
  }
  if (manual) sessionStorage.setItem(locationSession(), "manual");
  const result = await run(async () => {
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
      mode: "HALL",
      automatic: false,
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
  if (active.value || unresolved.value || busy.value) return;
  if (!props.simulation) {
    locationStatus.value = "正在定位…";
    const located = await run(currentLocation);
    if (!alive) return;
    locationStatus.value = "";
    if (located) {
      cityName.value = located.city;
      pick(
        { ...located.point, name: located.name, node_id: null },
        "起点",
        "设备定位",
      );
      tripMap.value?.recenter();
    }
    return;
  }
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
        mode: "HALL",
        automatic: false,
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
function focusPlace(target: "起点" | "终点") {
  pointSequence++;
  clearTimeout(searchTimer);
  searching.value = false;
  selecting.value = target;
  keyword.value = target === "起点" ? originText.value : destinationText.value;
  results.value = [];
  searchSequence++;
}
function editPlace(target: "起点" | "终点") {
  pointSequence++;
  selecting.value = target;
  keyword.value = target === "起点" ? originText.value : destinationText.value;
  searchSequence++;
  searching.value = false;
  clearTimeout(searchTimer);
  results.value = [];
  placeMessage.value = "请从搜索结果确认地址";
  searchTimer = setTimeout(() => void search(), 350);
}
function pick(
  p: Types["PlaceDTO"],
  target = selecting.value,
  source = "高德地址",
) {
  if (active.value || unresolved.value) return;
  const place = {
    name: p.name,
    longitude: p.longitude,
    latitude: p.latitude,
    coord_system: p.coord_system,
    node_id: null,
  };
  placeDetails.set(
    placeKey(place),
    source + " · " + businessTime.format(new Date()),
  );
  pointSequence++;
  if (target === "起点") {
    origin.value = place;
    originText.value = place.name;
    selecting.value = "终点";
  } else {
    destination.value = place;
    destinationText.value = place.name;
  }
  searchSequence++;
  searching.value = false;
  clearTimeout(searchTimer);
  results.value = [];
  keyword.value = "";
  placeMessage.value = "已确认" + target + "：" + place.name;
  mapSelecting.value = false;
}
function swapPlaces() {
  if (busy.value || unresolved.value || !placesConfirmed.value) return;
  const previous = origin.value;
  origin.value = destination.value;
  destination.value = previous;
  searchSequence++;
  pointSequence++;
  clearTimeout(searchTimer);
  results.value = [];
  keyword.value = "";
  placeMessage.value = "起终点已交换，请重新确认路线和价格";
}
function useSaved(p: Types["PlaceDTO"], city: string) {
  pick(p, selecting.value, "常用地址");
  if (scene.value && city !== scene.value.city) {
    placeMessage.value =
      "该地址位于" + city + "，请核对上车城市；跨城终点可直接使用。";
  }
}
async function mapPick(point: Point) {
  if (active.value || unresolved.value) return;
  const current = ++pointSequence;
  const target = selecting.value;
  placeMessage.value = "正在识别地图地址…";
  try {
    const place =
      !props.simulation || capabilities.value?.amap_configured
        ? await mapPort.reverse_geocode(point)
        : undefined;
    if (current !== pointSequence || !alive || selecting.value !== target)
      return;
    pick(
      {
        ...point,
        name:
          place?.address?.slice(0, 100) ||
          `地图选点 ${point.longitude.toFixed(5)}, ${point.latitude.toFixed(5)}`,
        node_id: null,
      },
      target,
    );
  } catch {
    if (current === pointSequence)
      placeMessage.value = "地址识别失败，请重新点选或输入地址搜索。";
  }
}
async function search() {
  const text = keyword.value.trim();
  if (!text) return;
  clearTimeout(searchTimer);
  const current = ++searchSequence;
  const target = selecting.value;
  searching.value = true;
  placeMessage.value = "正在搜索真实地址…";
  try {
    const matches = await mapPort.search(
      text,
      scene.value?.city ?? cityName.value,
    );
    if (current !== searchSequence || !alive || target !== selecting.value)
      return;
    results.value = matches;
    placeMessage.value = matches.length
      ? "请选择与实际位置一致的地址"
      : "没有找到该地址，请补充名称或在地图选点。";
  } catch {
    if (current === searchSequence)
      placeMessage.value = "地址搜索暂不可用，请重试或在地图选点。";
  } finally {
    if (current === searchSequence) searching.value = false;
  }
}
const placesConfirmed = computed(
  () =>
    !!origin.value &&
    !!destination.value &&
    originText.value === origin.value.name &&
    destinationText.value === destination.value.name,
);
async function changeCoupon(id: string) {
  const revision = tripRevision;
  const item = selected.value;
  if (!item || unresolved.value || busy.value) return;
  const coupon = item.coupons.find((c) => c.promotion_version_id === id);
  const fresh = await run(() =>
    rideQuote(scene.value?.id, {
      ...item.request,
      promotion_version_id: coupon?.promotion_version_id ?? null,
    }),
  );
  if (!alive || revision !== tripRevision) return;
  if (!fresh) {
    invalidatePrice("优惠变更未确认，请重新获取报价。");
    return;
  }
  item.coupon = coupon;
  item.quote = fresh;
  offer.value = fresh;
  preferences.set(item.vehicle.id, id);
  pendingKey.value = crypto.randomUUID();
}
function invalidatePrice(reason: string) {
  quotes.value = [];
  offer.value = undefined;
  quoteFailures.value = [reason];
}
async function quote() {
  const revision = tripRevision;
  if (
    (props.simulation && !scene.value) ||
    busy.value ||
    unresolved.value ||
    !placesConfirmed.value ||
    !origin.value ||
    !destination.value ||
    samePoint(origin.value, destination.value)
  )
    return;
  validation.value = props.reservation
    ? reservationMessage(departure.value)
    : "";
  if (validation.value) return;
  const previous = selected.value;
  stage.value = "cars";
  offer.value = undefined;
  quotes.value = [];
  quoteFailures.value = [];
  selectedType.value = "";
  const result = await run(async () => {
    const vehicles = (await vehicleTypes()).filter(
      (v) =>
        v.enabled &&
        (!props.simulation ||
          (scene.value!.vehicle_type_ids?.length
            ? scene.value!.vehicle_type_ids!
            : [scene.value!.vehicle_type_id]
          ).includes(v.id)),
    );
    const result = await loadCityQuotes(
      scene.value?.id,
      vehicles,
      origin.value!,
      destination.value!,
      props.reservation ? departure.value + ":00+08:00" : undefined,
      preferences,
    );
    if (!alive || revision !== tripRevision) return;
    quoteFailures.value = result.failed;
    if (!result.items.length && !result.failed.length)
      quoteFailures.value = ["暂无可用车型，请稍后重试。"];
    return result.items;
  });
  if (!alive || revision !== tripRevision) return;
  if (!result) quoteFailures.value = ["车型报价未能加载"];
  if (result?.length) {
    quotes.value = result;
    const next =
      result.find((item) => item.vehicle.id === previous?.vehicle.id) ??
      result[0];
    selectedType.value = next.vehicle.id;
    if (previous) message.value = quoteChange(previous.quote, next.quote);
    pendingKey.value = crypto.randomUUID();
  }
}
function openPlaces(target: "起点" | "终点" = "终点") {
  if (!active.value && !unresolved.value && !busy.value) {
    focusPlace(target);
    stage.value = "places";
  }
}
async function book() {
  if (busy.value) return;
  if (!props.simulation) {
    await run(async () => {
      if (!realBooking.pending.value) {
        const item = selected.value;
        if (!item || expired.value) return;
        if (
          props.reservation &&
          (validation.value = reservationMessage(departure.value))
        ) {
          stage.value = "places";
          return;
        }
        await realQuote.load(
          {
            ...item.request,
            promotion_version_id: item.quote.promotion_version_id,
          },
          item.quote,
        );
        if (!realQuote.offer.value) throw new Error(realQuote.error.value);
        realQuote.confirm();
      }
      const id = await realBooking.submit(
        props.reservation ? "RESERVATION" : "IMMEDIATE",
        props.reservation ? departure.value + ":00+08:00" : undefined,
      );
      if (!alive) return;
      if (id) {
        await router.push("/passenger/orders/" + id);
        return;
      }
      if (!realBooking.pending.value) {
        if (selected.value && realQuote.offer.value) {
          selected.value.quote = offer.value = realQuote.offer.value;
          selected.value.coupon = selected.value.coupons.find(
            (c) => c.promotion_version_id === offer.value?.promotion_version_id,
          );
          message.value = realQuote.change.value;
        } else {
          invalidatePrice(
            realBooking.message.value ||
              realQuote.error.value ||
              "请重新获取报价",
          );
        }
      }
    });
    return;
  }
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
    :class="{
      'choosing-cars': stage === 'cars' && !active,
      'map-picking': mapSelecting,
    }"
  >
    <header class="rider-top">
      <div class="rider-brand">
        <span class="brand-mark">同</span><b>同途出行</b>
      </div>
      <div
        v-if="auth.demo"
        class="ride-source"
        role="group"
        aria-label="用车环境"
      >
        <button
          v-for="mode in [false, true]"
          :key="String(mode)"
          :aria-pressed="simulation === mode"
          :disabled="busy || unresolved"
          @click="
            router.push({
              path: '/passenger',
              query: mode ? { mode: 'simulation' } : {},
            })
          "
        >
          {{ mode ? "模拟体验" : "实际用车" }}
        </button>
      </div>
      <RouterLink to="/passenger/me" class="rider-user"
        >{{ auth.user?.display_name }} <span>›</span></RouterLink
      >
    </header>
    <div class="rider-map-area">
      <div class="map-city-row">
        <button
          class="city-pill"
          :disabled="busy || !!active || unresolved"
          @click="
            cityInput = cityName;
            showCity = !showCity;
          "
        >
          {{ scene?.city || cityName }} <span>⌄</span></button
        ><span class="nearby-pill"
          ><i></i
          >{{
            simulation
              ? "模拟车队 · " + idle + " 辆空闲"
              : !origin
                ? "选定起点后查看附近车辆"
                : nearby.error.value ||
                  (nearby.data.value
                    ? "附近空闲车辆 · " + nearby.vehicles.value.length + " 辆"
                    : "正在查询附近车辆…")
          }}</span
        >
      </div>
      <div class="rider-map" v-if="!simulation || scene">
        <TripMap
          ref="tripMap"
          immersive
          :origin="tripStops.origin"
          :destination="tripStops.destination"
          :route="active?.service_route.polyline ?? offer?.route.polyline"
          :stops="shownStops"
          :drivers="simulation ? scene?.drivers : nearby.vehicles.value"
          :reference="reference.data.value?.polyline"
          :city-center="simulation ? undefined : realCenter"
          :city-label="simulation ? undefined : cityName"
          :auto-load="!simulation || capabilities?.amap_configured"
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
        <button v-if="!loading && !autoStarting" @click="router.go(0)">
          重新加载
        </button>
      </div>
      <div class="map-action-stack">
        <button
          title="定位我的城市"
          aria-label="定位我的城市"
          :disabled="busy || !!active || unresolved"
          @click="locate"
        >
          <Aim />
        </button>
      </div>
      <span class="map-data-note">{{
        !simulation
          ? "实际运力 · 车辆为近似位置"
          : capabilities?.amap_configured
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
          v-model="cityInput"
          maxlength="40"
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
            cityInput = city.name;
            create();
          "
        >
          {{ city.name }}
        </button>
      </div>
      <button class="text-muted" @click="showCity = false">关闭</button>
    </div>
    <div class="rider-notice" v-if="message" role="alert">
      {{ message }}<button @click="message = ''">关闭</button>
    </div>
    <div class="booking-recovery" v-if="unresolved && !active" role="status">
      上次叫车结果未确认。<button :disabled="busy" @click="book">
        恢复叫车结果
      </button>
    </div>
    <div v-if="mapSelecting" class="map-pick-banner" role="status">
      {{
        placeMessage === "正在识别地图地址…" ||
        placeMessage.startsWith("地址识别失败")
          ? placeMessage
          : "点击地图选择" + selecting + "，可先拖动或缩放"
      }}<button
        @click="
          mapSelecting = false;
          pointSequence++;
        "
      >
        返回地址输入
      </button>
    </div>
    <section class="rider-sheet" v-if="!simulation || scene">
      <div class="sheet-handle"></div>
      <template v-if="active">
        <div class="sheet-title">
          <h2>{{ active.display_status }}</h2>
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
          <RouterLink to="/passenger/simulator">查看场景码 →</RouterLink>
        </div>
        <LiveTrip v-if="active.driver" :order="active" />
      </template>
      <template v-else-if="stage === 'home'">
        <div class="home-intro">
          <h1>{{ reservation ? "预约一趟行程" : "今天想去哪里？" }}</h1>
          <div
            v-if="!simulation"
            class="ride-timing"
            role="group"
            aria-label="出发方式"
          >
            <button
              v-for="later in [false, true]"
              :key="String(later)"
              :aria-pressed="reservation === later"
              :disabled="busy || unresolved"
              @click="
                router.replace({
                  path: '/passenger',
                  query: later ? { trip: 'reservation' } : {},
                })
              "
            >
              {{ later ? "预约用车" : "现在出发" }}
            </button>
          </div>
        </div>
        <button
          class="pickup-line"
          :disabled="unresolved"
          @click="openPlaces('起点')"
        >
          <i class="point-green"></i
          ><template v-if="origin"
            >从 <b>{{ origin.name }}</b> 上车</template
          ><b v-else>选择上车点</b><span>›</span>
        </button>
        <button
          class="destination-search"
          :disabled="unresolved"
          @click="openPlaces('终点')"
        >
          <Search /><span>输入目的地</span><i>›</i>
        </button>
        <ActiveTripNotice v-if="!simulation" />
        <div class="home-shortcuts">
          <RouterLink to="/passenger/contacts"
            ><Service />安全联系人</RouterLink
          >
          <RouterLink v-if="simulation" to="/passenger/simulator"
            >场景码与设置 ›</RouterLink
          >
        </div>
      </template>
      <template v-else-if="stage === 'places'">
        <div class="sheet-title">
          <button class="back-link" :disabled="busy" @click="stage = 'home'">
            <ArrowLeft />返回
          </button>
          <h2>你要去哪里</h2>
          <span>{{ cityName }}</span>
        </div>
        <div class="address-fields">
          <label :class="{ focused: selecting === '起点' }">
            <i class="point-green"></i
            ><input
              v-model="originText"
              aria-label="上车地点"
              placeholder="输入上车地址"
              :disabled="busy || unresolved"
              @focus="focusPlace('起点')"
              @input="editPlace('起点')"
              @keydown.enter.prevent="search"
            />
          </label>
          <label :class="{ focused: selecting === '终点' }">
            <i class="point-orange"></i
            ><input
              v-model="destinationText"
              aria-label="目的地"
              placeholder="输入目的地、商圈、车站"
              :disabled="busy || unresolved"
              @focus="focusPlace('终点')"
              @input="editPlace('终点')"
              @keydown.enter.prevent="search"
            />
          </label>
        </div>
        <div class="place-actions">
          <button
            :disabled="busy || !placesConfirmed || unresolved"
            @click="swapPlaces"
          >
            交换起终点
          </button>
          <button :disabled="searching || !keyword.trim()" @click="search">
            {{ searching ? "正在搜索…" : "搜索地址" }}
          </button>
          <button :disabled="busy" @click="mapSelecting = true">
            地图选{{ selecting }}
          </button>
        </div>
        <p class="place-note" role="status">
          {{ placeMessage || "输入地址后从搜索结果确认地点，或点击地图选点。" }}
        </p>
        <div class="suggested-places">
          <button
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
          </button>
          <details v-if="simulation && !capabilities?.amap_configured">
            <summary>演示站点（非真实地址）</summary>
            <button
              v-for="p in shownStops"
              :key="p.name"
              @click="pick(p, selecting, '演示站点')"
            >
              {{ p.name }}
            </button>
          </details>
        </div>
        <details
          class="ride-extra"
          v-if="!simulation && (origin || destination)"
        >
          <summary>已选地点详情</summary>
          <small v-if="origin"
            >起 · {{ origin.name }} · {{ describePlace(origin) }}</small
          >
          <small v-if="destination"
            >终 · {{ destination.name }} ·
            {{ describePlace(destination) }}</small
          >
        </details>
        <details class="ride-extra" v-if="!simulation">
          <summary>手动输入坐标</summary>
          <form @submit.prevent="manualPoint">
            <input
              v-model.number="longitude"
              aria-label="经度"
              placeholder="GCJ02 经度"
              type="number"
              step="any"
              min="-180"
              max="180"
              required
            />
            <input
              v-model.number="latitude"
              aria-label="纬度"
              placeholder="纬度"
              type="number"
              step="any"
              min="-90"
              max="90"
              required
            />
            <button :disabled="busy || unresolved">设为{{ selecting }}</button>
          </form>
        </details>
        <div
          class="ride-extra"
          v-if="
            !simulation && placesConfirmed && !samePoint(origin, destination)
          "
        >
          <button
            :disabled="reference.loading.value"
            @click="reference.data.value ? reference.reset() : reference.load()"
          >
            {{ reference.data.value ? "收起参考路线" : "查看高德参考路线" }}
          </button>
          <small v-if="reference.failed.value"
            >暂未获取到参考路线，可继续查询正式报价。</small
          >
          <small v-if="reference.data.value"
            >虚线 · {{ reference.data.value.distance_m }} 米，约
            {{ Math.ceil(reference.data.value.duration_s / 60) }} 分钟 ·
            {{ businessTime.format(new Date(reference.data.value.updated_at)) }}
            更新，仅供参考。</small
          >
        </div>
        <label v-if="reservation" class="ride-extra ride-departure"
          >预约出发时间（北京时间）
          <input
            v-model="departure"
            type="datetime-local"
            :disabled="busy || unresolved"
          />
          <small role="status">{{
            validation || "可预约 30 分钟后至 7 天内的行程"
          }}</small>
        </label>
        <SavedPlaces
          :place="
            selecting === '起点'
              ? originText === origin?.name
                ? origin
                : undefined
              : destinationText === destination?.name
                ? destination
                : undefined
          "
          :city="cityName"
          selectable
          @pick="useSaved"
        />
        <button
          class="ride-solid full"
          :disabled="
            busy ||
            unresolved ||
            !placesConfirmed ||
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
            :disabled="busy || unresolved"
            @click="stage = 'places'"
          >
            <ArrowLeft />修改行程</button
          ><span>{{
            offer
              ? (offer.route.distance_m / 1000).toFixed(1) +
                " 公里 · 约 " +
                Math.ceil((offer.service_eta.duration_s ?? 0) / 60) +
                " 分钟"
              : busy
                ? "正在计算行程"
                : "等待有效报价"
          }}</span>
        </div>
        <p v-if="offer" class="route-estimate" role="status">
          {{
            offer.route.source === "AMAP"
              ? "高德驾车路线"
              : "自主 Dijkstra · 模拟路网"
          }}
          · 预计 {{ etaDisplay(offer.service_eta)?.arrival }} 到达（上车后）
        </p>
        <div class="compact-route">
          <span><i class="point-green"></i>{{ origin?.name }}</span
          ><span>→</span
          ><span><i class="point-orange"></i>{{ destination?.name }}</span>
        </div>
        <div class="cars-intro">
          <b>{{ idle ? "附近有车，为你推荐" : "选择适合你的车型" }}</b
          ><small>按车型查看预计车费，可在下方更换优惠券</small>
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
            :disabled="busy || unresolved"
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
                >{{ supplyLabel(item.vehicle.id) }} ·
                {{
                  item.vehicle.code === "CITY_SIX"
                    ? "宽敞六座"
                    : item.vehicle.code === "CITY_COMFORT"
                      ? "舒适出行"
                      : "经济实惠"
                }}</small
              >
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
              ><small v-else>{{
                item.coupons.length ? "未使用优惠券" : "未抵扣"
              }}</small>
            </div>
            <span class="car-radio">{{
              selectedType === item.vehicle.id ? "✓" : ""
            }}</span>
          </button>
        </div>
        <QuoteCard v-if="offer && selected" :offer="offer" :expired="expired">
          <div class="ride-coupons" v-if="selected.coupons.length">
            <label
              ><input
                type="checkbox"
                :checked="!!selected.coupon"
                :disabled="busy || unresolved"
                @change="
                  changeCoupon(
                    selected.coupon
                      ? ''
                      : selected.coupons[0].promotion_version_id,
                  )
                "
              />使用优惠券
              <span>{{ selected.coupon?.name ?? "未使用" }}</span></label
            >
            <CouponList
              :items="selected.coupons"
              :vehicles="quotes.map((q) => q.vehicle)"
              :selected="selected.coupon?.promotion_version_id ?? ''"
              :disabled="busy || unresolved"
              @choose="changeCoupon"
            />
          </div>
        </QuoteCard>
        <div v-if="offer || quotes.length" class="booking-bottom">
          <div>
            <small>{{
              expired
                ? "报价已过期"
                : Number(offer?.fare.discount) > 0
                  ? "券后预估价"
                  : "预估车费"
            }}</small
            ><strong>{{ offer ? "¥" + offer.fare.total : "—" }}</strong>
          </div>
          <button
            v-if="expired && quotes.length"
            class="ride-solid"
            :disabled="busy || unresolved"
            @click="quote"
          >
            重新获取价格</button
          ><button
            v-else
            class="ride-solid"
            :disabled="busy || !offer || unresolved"
            @click="book"
          >
            {{ busy ? "正在处理…" : reservation ? "预约叫车" : "立即打车" }}
          </button>
        </div>
      </template>
    </section>
  </div>
</template>
<style src="../../styles/rider.css"></style>
