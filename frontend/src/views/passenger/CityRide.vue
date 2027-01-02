<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { isAxiosError } from "axios";
import { cityApi } from "../../api/city";
import { latestDropoff } from "../../api/experience";
import { useCity } from "../../composables/useCity";
import { mapPort } from "../../api/map";
import { useAuth } from "../../stores/auth";
import TripMap from "../../components/TripMap.vue";
import SavedPlaces from "../../components/SavedPlaces.vue";
import CarIcon from "../../components/CarIcon.vue";
import { vehicleTypes } from "../../api/passenger";
import { samePoint } from "../../components/mapGeometry";
import { loadCityQuotes, rideQuote } from "./cityQuotes";
import {
  businessTime,
  etaDisplay,
  positionFreshness,
  reservationMessage,
} from "./trip";
import {
  addressCity,
  currentLocation,
  UnconvertedLocation,
} from "./currentLocation";
import { passengerNavigationHidden } from "../../composables/passengerNavigation";
import {
  ArrowLeft,
  Location,
  Aim,
  Service,
  FullScreen,
} from "@element-plus/icons-vue";
import type { Types } from "../../api/http";
import { getOrder } from "../../api/order";
import type { MapStop, Point } from "../../types/passenger";

import { useRoute, useRouter } from "vue-router";
import { useNearbyVehicles } from "../../composables/nearbyVehicles";
import ActiveTripNotice from "../../components/ActiveTripNotice.vue";
import QuoteCard from "./QuoteCard.vue";
import CouponCenter from "./CouponCenter.vue";
import RideCityPicker from "./RideCityPicker.vue";
import type { RideCity } from "./citySearch";
import CouponList from "./CouponList.vue";
import { useQuery } from "./useQuery";
import { useQuote, quoteChange } from "./useQuote";
import { useBooking } from "./useBooking";

const props = defineProps<{ reservation: boolean }>();
const router = useRouter();
const route = useRoute();
const pickupNote = ref("");
const auth = useAuth();
const realQuote = useQuote("AMAP");
const realBooking = useBooking(realQuote, () =>
  auth.user?.role === "PASSENGER" ? auth.user.id : undefined,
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
const realCenter = ref<Point>();
const { busy: working, message, run } = useCity(false);
const busy = computed(() => working.value || realBooking.busy.value);
const cityName = ref("");
const cityLabel = computed(
  () => cityName.value || (locating.value ? "定位中" : "选择城市"),
);
const stage = ref<"home" | "places" | "cars">("home");
const showCity = ref(false);
const locationStatus = ref("");
const locating = ref(false);
const citySelected = ref(false);
const deviceFix = ref<UnconvertedLocation["position"]>();
const tripMap = ref<InstanceType<typeof TripMap>>();
const mapDialog = ref<HTMLDialogElement>();
const mapExpanded = ref(false);
const expandButton = ref<HTMLButtonElement>();
function expandMap() {
  if (stage.value !== "home" || mapExpanded.value || !mapDialog.value) return;
  showCity.value = false;
  mapDialog.value.showModal();
  mapExpanded.value = true;
}
function restoreMap() {
  mapExpanded.value = false;
  expandButton.value?.focus({ preventScroll: true });
}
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
  if (typeof route.query.repeat === "string")
    void restoreRide(route.query.repeat, route.query.direction === "return");
  else void restorePickup(true);
  window.addEventListener("pageshow", restoreLocation);
  clock = setInterval(() => (now.value = Date.now()), 1000);
});
async function restoreRide(id: string, reverse: boolean) {
  const revision = pickupRevision;
  const changes = tripRevision;
  try {
    if (!/^[1-9][0-9]*$/.test(id)) throw new Error();
    const previous = await getOrder(id);
    if (
      !alive ||
      revision !== pickupRevision ||
      changes !== tripRevision ||
      unresolved.value
    )
      return;
    const start = reverse ? previous.destination : previous.origin;
    const end = reverse ? previous.origin : previous.destination;
    pick(start, "起点", "历史行程");
    pick(end, "终点", "历史行程");
    stage.value = "places";
    placeMessage.value = "已带入历史地点，请核对后获取本次报价。";
    await router.replace({ path: route.path });
  } catch {
    if (alive) placeMessage.value = "无法读取原行程，请重新选择地点。";
  }
}
function restoreLocation(event: PageTransitionEvent) {
  if (event.persisted) void restorePickup(!origin.value);
}
onUnmounted(() => {
  clearInterval(clock);
  window.removeEventListener("pageshow", restoreLocation);
});
const selected = computed(() =>
  quotes.value.find((q) => q.vehicle.id === selectedType.value),
);
watch(selected, (value) => {
  offer.value = value?.quote;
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
let pickupRevision = 0;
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
const searching = ref(false);
const sceneBookingPrefix = () => `city-booking:${auth.user?.id}:`;
type SceneBooking = { quote_id: string; key: string; sceneId: string };
function restoreSceneBooking(): SceneBooking | undefined {
  if (!auth.demo) return;
  const prefix = sceneBookingPrefix();
  for (let i = 0; i < sessionStorage.length; i++) {
    const key = sessionStorage.key(i);
    if (!key?.startsWith(prefix)) continue;
    try {
      const saved = JSON.parse(sessionStorage.getItem(key) ?? "null");
      if (
        saved &&
        typeof saved.quote_id === "string" &&
        typeof saved.key === "string"
      )
        return {
          quote_id: saved.quote_id,
          key: saved.key,
          sceneId: key.slice(prefix.length),
        };
    } catch {
      /* Ignore malformed records from older sessions. */
    }
  }
}
const pendingBooking = ref(restoreSceneBooking());
const unresolved = computed(
  () => !!pendingBooking.value || !!realBooking.pending.value,
);
const activeTrip = ref<Types["OrderDTO"] | null>(null);
let lastDropoffId = "";
let lookupSequence = 0;
async function restorePickup(useDevice: boolean) {
  const lookup = ++lookupSequence;
  const revision = pickupRevision;
  const dropoff = await latestDropoff().catch(() => undefined);
  if (
    !alive ||
    lookup !== lookupSequence ||
    revision !== pickupRevision ||
    unresolved.value ||
    busy.value
  )
    return;
  if (!dropoff) {
    if (useDevice || (!origin.value && !route.query.repeat)) await locate(true);
    return;
  }
  if (dropoff.order_id === lastDropoffId) return;
  lastDropoffId = dropoff.order_id;
  pickupRevision++;
  const place = { ...dropoff.place, node_id: null };
  origin.value = place;
  if (samePoint(place, destination.value)) destination.value = undefined;
  placeDetails.set(placeKey(place), "上次下车点");
  locationStatus.value = "已使用上次下车点作为上车位置。";
  deviceFix.value = undefined;
  void setPickupCity(place);
  await nextTick();
  tripMap.value?.recenter();
}
function receiveTrip(next: Types["OrderDTO"] | null) {
  const previous = activeTrip.value;
  activeTrip.value = next;
  if (
    (next?.status === "WAIT_PAYMENT" && next.id !== lastDropoffId) ||
    (previous && previous.id !== next?.id)
  ) {
    void restorePickup(false);
  }
}
const riding = computed(() =>
  stage.value === "home" &&
  !mapSelecting.value &&
  activeTrip.value?.status === "IN_TRIP"
    ? activeTrip.value
    : undefined,
);
const riderPosition = computed(() => {
  const position = riding.value?.position;
  return position?.coord_system === "GCJ02" ? position : undefined;
});
const riderFix = computed(() =>
  positionFreshness(riderPosition.value?.collected_at, now.value),
);
const nearby = useNearbyVehicles(() =>
  riding.value
    ? undefined
    : (origin.value ?? (citySelected.value ? realCenter.value : undefined)),
);
const experienceCar = computed(() =>
  nearby.data.value?.experience?.find((car) => car.paired),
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
function clearPending() {
  if (pendingBooking.value)
    sessionStorage.removeItem(
      sceneBookingPrefix() + pendingBooking.value.sceneId,
    );
  pendingBooking.value = undefined;
}
const idle = computed(() => nearby.vehicles.value.length);
function supplyLabel(vehicleId: string) {
  if (experienceCar.value?.vehicle_type_id === vehicleId) return "1 辆可接单";
  const fleet = nearby.data.value?.vehicles;
  if (!fleet) return "运力待更新";
  return (
    fleet.filter((d) => d.vehicle_type_id === vehicleId).length + " 辆空闲"
  );
}
watch([origin, destination, departure, () => props.reservation], () => {
  tripRevision++;
  reference.reset();
  preferences.clear();
  validation.value = "";
  realQuote.reset();
  if (stage.value === "cars") stage.value = "places";
  offer.value = undefined;
  quotes.value = [];
  selectedType.value = "";
});
const expired = computed(
  () => !offer.value || now.value >= Date.parse(offer.value.expires_at),
);
async function switchCity(city: RideCity) {
  if (unresolved.value || busy.value) return;
  realCenter.value = {
    longitude: city.longitude,
    latitude: city.latitude,
    coord_system: "GCJ02",
  };
  citySelected.value = true;
  cityName.value = city.name;
  origin.value = destination.value = undefined;
  originText.value = destinationText.value = "";
  focusPlace("起点");
  stage.value = "home";
  showCity.value = false;
  locationStatus.value = "";
  deviceFix.value = undefined;
  placeMessage.value = "";
  mapSelecting.value = false;
  await nextTick();
  tripMap.value?.recenter();
}
async function locate(automatic = false) {
  if (locating.value || (!automatic && (unresolved.value || busy.value)))
    return;
  if (!automatic) pickupRevision++;
  const initialPickup = pickupRevision;
  const current = ++pointSequence;
  locating.value = true;
  deviceFix.value = undefined;
  locationStatus.value = "正在获取设备位置…";
  try {
    const located = await currentLocation();
    if (
      !alive ||
      initialPickup !== pickupRevision ||
      (!automatic && current !== pointSequence)
    )
      return;
    cityName.value = located.city || "";
    realCenter.value = located.point;
    const place = { ...located.point, name: located.name, node_id: null };
    if (!unresolved.value && !busy.value) {
      if (automatic) {
        // Updating the pickup must not interrupt a destination search already in progress.
        placeDetails.set(
          placeKey(place),
          "设备定位 · " + businessTime.format(new Date(located.collectedAt)),
        );
        origin.value = place;
      } else {
        pick(
          place,
          "起点",
          "设备定位",
          new Date(located.collectedAt),
          located.city,
        );
      }
    }
    locationStatus.value =
      "设备精度约 " + Math.ceil(located.accuracy) + " 米，请核对上车点。";
    await nextTick();
    tripMap.value?.recenter();
  } catch (error) {
    if (alive && current === pointSequence) {
      if (error instanceof UnconvertedLocation)
        deviceFix.value = error.position;
      locationStatus.value =
        error instanceof Error ? error.message : "定位暂不可用，请手动选点。";
    }
  } finally {
    if (alive) {
      locating.value = false;
      if (locationStatus.value === "正在获取设备位置…")
        locationStatus.value = "";
    }
  }
}
function focusPlace(target: "起点" | "终点") {
  if (target === "起点") pickupRevision++;
  pointSequence++;
  clearTimeout(searchTimer);
  searching.value = false;
  selecting.value = target;
  keyword.value = target === "起点" ? originText.value : destinationText.value;
  results.value = [];
  searchSequence++;
}
function editPlace(target: "起点" | "终点") {
  if (target === "起点") pickupRevision++;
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
async function setPickupCity(place: Types["PlaceDTO"], knownCity?: string) {
  realCenter.value = place;
  const center = realCenter.value;
  cityName.value = knownCity || "";
  if (knownCity) return;
  const address = await mapPort.reverse_geocode(place).catch(() => undefined);
  if (alive && realCenter.value === center) {
    cityName.value = addressCity(address?.address) || "";
  }
}
function pick(
  p: Types["PlaceDTO"] & { address?: string | null },
  target = selecting.value,
  source = "高德地址",
  collected = new Date(),
  knownCity?: string,
) {
  if (unresolved.value) return;
  const place = {
    name: p.name,
    longitude: p.longitude,
    latitude: p.latitude,
    coord_system: p.coord_system,
    node_id: null,
  };
  placeDetails.set(
    placeKey(place),
    source + " · " + businessTime.format(collected),
  );
  pointSequence++;
  if (target === "起点") {
    pickupRevision++;
    origin.value = place;
    void setPickupCity(place, knownCity ?? addressCity(p.address));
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
  pickupRevision++;
  const previous = origin.value;
  origin.value = destination.value;
  destination.value = previous;
  if (origin.value) void setPickupCity(origin.value);
  searchSequence++;
  pointSequence++;
  clearTimeout(searchTimer);
  results.value = [];
  keyword.value = "";
  placeMessage.value = "起终点已交换，请重新确认路线和价格";
}
function useSaved(p: Types["PlaceDTO"], city: string) {
  pick(p, selecting.value, "常用地址", new Date(), city);
  if (city !== cityName.value) {
    placeMessage.value =
      "该地址位于" + city + "，请核对上车城市；跨城终点可直接使用。";
  }
}
async function mapPick(point: Point) {
  if (unresolved.value || busy.value || !mapSelecting.value) return;
  const current = ++pointSequence;
  const target = selecting.value;
  if (target === "起点") pickupRevision++;
  placeMessage.value = "正在识别地图地址…";
  const address = await mapPort.reverse_geocode(point).catch(() => undefined);
  if (current !== pointSequence || !alive || selecting.value !== target) return;
  const name =
    address?.address?.slice(0, 100) ||
    `地图选点 ${point.longitude.toFixed(5)}, ${point.latitude.toFixed(5)}`;
  pick(
    { ...point, name, node_id: null },
    target,
    "地图选点",
    new Date(),
    addressCity(address?.address),
  );
  if (!address?.address)
    placeMessage.value = "已保留选点坐标，暂未取得街道地址，请核对位置。";
}
async function search(nationwide = false) {
  const text = keyword.value.trim();
  if (!text || unresolved.value || busy.value) return;
  clearTimeout(searchTimer);
  const current = ++searchSequence;
  const target = selecting.value;
  searching.value = true;
  placeMessage.value = "正在搜索真实地址…";
  try {
    const matches = await mapPort.search(
      text,
      nationwide ? "" : cityName.value,
    );
    if (current !== searchSequence || !alive || target !== selecting.value)
      return;
    results.value = matches;
    placeMessage.value = matches.length
      ? "请选择与实际位置一致的地址"
      : "没有找到该地址，请补充名称或在地图选点。";
  } catch {
    if (current === searchSequence)
      placeMessage.value = "地址搜索暂不可用，可选择常用地址或手动输入坐标。";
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
    rideQuote(undefined, {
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
}
function invalidatePrice(reason: string) {
  quotes.value = [];
  offer.value = undefined;
  quoteFailures.value = [reason];
}
async function quote() {
  const revision = tripRevision;
  if (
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
        (!experienceCar.value || v.id === experienceCar.value.vehicle_type_id),
    );
    const result = await loadCityQuotes(
      undefined,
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
  }
}
function openPlaces(target: "起点" | "终点" = "终点") {
  if (!unresolved.value && !busy.value) {
    focusPlace(target);
    stage.value = "places";
  }
}
async function book() {
  if (busy.value) return;
  if (!pendingBooking.value) {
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
        pickupNote.value,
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
  const pending = pendingBooking.value;
  const result = await run(async () => {
    try {
      return await cityApi.book(
        pending.sceneId,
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
    if (alive) await router.push("/passenger/orders/" + result.id);
  }
}
</script>

<template>
  <header class="rider-top">
    <div class="rider-brand">
      <span class="brand-mark">同</span><b>同途出行</b>
    </div>
    <RouterLink to="/passenger/me" class="rider-user"
      >{{ auth.user?.display_name }} <span>›</span></RouterLink
    >
  </header>
  <div
    class="rider-shell rider-workspace"
    :class="{
      'ride-home': stage === 'home',
      'choosing-cars': stage === 'cars',
      'map-picking': mapSelecting,
    }"
  >
    <div class="rider-map-area">
      <div class="map-city-row">
        <span v-if="riding" class="city-pill">行程中</span>
        <button
          v-else
          class="city-pill"
          :disabled="busy || unresolved"
          @click="showCity = !showCity"
        >
          {{ cityLabel }} <span>⌄</span></button
        ><span class="nearby-pill"
          ><i></i
          >{{
            riding
              ? !riderFix
                ? "等待车辆定位"
                : riderFix.stale
                  ? "乘车位置待更新"
                  : "我的乘车位置"
              : !origin
                ? "选定起点后查看附近车辆"
                : nearby.error.value ||
                  (nearby.data.value
                    ? "附近空闲车辆 · " + nearby.vehicles.value.length + " 辆"
                    : "正在查询附近车辆…")
          }}</span
        >
      </div>
      <Teleport :to="mapDialog ?? 'body'" :disabled="!mapExpanded">
        <div class="rider-map">
          <TripMap
            v-if="riding"
            :key="riding.id"
            immersive
            wide
            auto-load
            follow-vehicle
            :camera-key="'passenger-trip-' + riding.id"
            :origin="riding.origin"
            :destination="riding.destination"
            :route="riding.service_route.polyline"
            :position="riderPosition"
            :position-stale="!riderFix || riderFix.stale"
            onboard-passenger
            @inspect="expandMap"
          />
          <TripMap
            v-else
            ref="tripMap"
            immersive
            :wide="stage === 'home'"
            :origin="origin"
            :destination="destination"
            :route="offer?.route.polyline"
            :drivers="nearby.vehicles.value"
            :reference="reference.data.value?.polyline"
            :city-center="realCenter"
            :city-label="cityLabel"
            :auto-load="!!realCenter || !!origin || !!destination"
            :selecting="mapSelecting ? selecting : undefined"
            @pick="pick"
            @point="mapPick"
            @inspect="expandMap"
          />
        </div>
      </Teleport>
      <button
        v-if="stage === 'home'"
        ref="expandButton"
        class="expand-ride-map"
        aria-haspopup="dialog"
        @click="expandMap"
      >
        <FullScreen />展开地图
      </button>
      <div v-if="!riding" class="map-action-stack">
        <button
          title="定位我的上车点"
          aria-label="定位我的上车点"
          :disabled="busy || locating || unresolved"
          @click="locate()"
        >
          <Aim />
        </button>
      </div>
      <span v-if="riding" class="map-data-note">{{
        riderPosition
          ? (riderPosition.source === "SIMULATED" ? "体验车辆" : "行程车辆") +
            " · " +
            businessTime.format(new Date(riderPosition.collected_at)) +
            " 更新"
          : "等待行程车辆上报位置"
      }}</span>
      <span v-else class="map-data-note">{{
        nearby.data.value?.experience
          ? "附近车辆为本机道路演示"
          : "附近车辆显示近似位置"
      }}</span>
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
    </div>
    <dialog
      ref="mapDialog"
      class="ride-map-dialog"
      aria-label="出行地图"
      @close="restoreMap"
    >
      <button class="collapse-ride-map" @click="mapDialog?.close()">
        <ArrowLeft />返回首页
      </button>
    </dialog>
    <RideCityPicker
      v-if="showCity"
      @select="switchCity"
      @close="showCity = false"
    />
    <div class="rider-notice" v-if="message" role="alert">
      {{ message }}<button @click="message = ''">关闭</button>
    </div>
    <div class="booking-recovery" v-if="unresolved" role="status">
      上次叫车结果未确认。<button :disabled="busy" @click="book">
        恢复叫车结果
      </button>
    </div>
    <section class="rider-sheet">
      <div class="sheet-handle"></div>
      <div class="locate-feedback" v-if="locationStatus">
        <span role="status">{{ locationStatus }}</span>
        <details v-if="deviceFix">
          <summary>查看设备坐标</summary>
          WGS84 · {{ deviceFix.longitude.toFixed(5) }},
          {{ deviceFix.latitude.toFixed(5) }} ·
          {{ businessTime.format(new Date(deviceFix.collected_at)) }} 采集
        </details>
      </div>
      <template v-if="stage === 'home'">
        <div class="home-intro">
          <h1>{{ reservation ? "预约一趟行程" : "今天想去哪里？" }}</h1>
          <div class="ride-timing" role="group" aria-label="出发方式">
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
      </template>
      <template v-else-if="stage === 'places'">
        <div class="sheet-title">
          <button class="back-link" :disabled="busy" @click="stage = 'home'">
            <ArrowLeft />返回
          </button>
          <h2>你要去哪里</h2>
          <span>{{ cityLabel }}</span>
        </div>
      </template>
      <template v-if="stage !== 'cars'">
        <div class="address-fields">
          <label :class="{ focused: selecting === '起点' }">
            <i class="point-green"></i><span v-if="stage === 'home'">起点</span
            ><input
              v-model="originText"
              aria-label="上车地点"
              placeholder="输入上车地址"
              :disabled="busy || unresolved"
              @focus="focusPlace('起点')"
              @input="editPlace('起点')"
              @keydown.enter.prevent="search()"
            />
          </label>
          <label :class="{ focused: selecting === '终点' }">
            <i class="point-orange"></i><span v-if="stage === 'home'">终点</span
            ><input
              v-model="destinationText"
              aria-label="目的地"
              placeholder="输入目的地、商圈、车站"
              :disabled="busy || unresolved"
              @focus="focusPlace('终点')"
              @input="editPlace('终点')"
              @keydown.enter.prevent="search()"
            />
          </label>
        </div>
        <div v-if="stage === 'places' || keyword.trim()" class="place-actions">
          <button
            :disabled="busy || !placesConfirmed || unresolved"
            @click="swapPlaces"
          >
            交换起终点
          </button>
          <button
            :disabled="busy || searching || !keyword.trim()"
            @click="search(true)"
          >
            {{ searching ? "正在搜索…" : "全国搜索" }}
          </button>
          <button
            :disabled="busy || unresolved || !tripMap?.canPick"
            :title="tripMap?.canPick ? undefined : '底图加载后可选点'"
            @click="
              stage = 'places';
              mapSelecting = true;
            "
          >
            地图选{{ selecting }}
          </button>
        </div>
        <button
          v-if="stage === 'places' && selecting === '起点'"
          class="inline-locate"
          :disabled="locating || busy || unresolved"
          @click="locate()"
        >
          <Aim />{{ locating ? "正在定位…" : "使用当前位置" }}
        </button>
        <p
          v-if="stage === 'places' || placeMessage"
          class="place-note"
          role="status"
        >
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
        </div>
        <template v-if="stage === 'places'">
          <details class="ride-extra" v-if="origin || destination">
            <summary>已选地点详情</summary>
            <small v-if="origin"
              >起 · {{ origin.name }} · {{ describePlace(origin) }}</small
            >
            <small v-if="destination"
              >终 · {{ destination.name }} ·
              {{ describePlace(destination) }}</small
            >
          </details>
          <details class="ride-extra">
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
              <button :disabled="busy || unresolved">
                设为{{ selecting }}
              </button>
            </form>
          </details>
          <div
            class="ride-extra"
            v-if="placesConfirmed && !samePoint(origin, destination)"
          >
            <button
              :disabled="reference.loading.value"
              @click="
                reference.data.value ? reference.reset() : reference.load()
              "
            >
              {{ reference.data.value ? "收起参考路线" : "查看高德参考路线" }}
            </button>
            <small v-if="reference.failed.value"
              >暂未获取到参考路线，可继续查询正式报价。</small
            >
            <small v-if="reference.data.value"
              >虚线 · {{ reference.data.value.distance_m }} 米，约
              {{ Math.ceil(reference.data.value.duration_s / 60) }} 分钟 ·
              {{
                businessTime.format(new Date(reference.data.value.updated_at))
              }}
              更新，仅供参考。</small
            >
          </div>
        </template>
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
          v-if="stage === 'places'"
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
          v-if="stage === 'places' || placesConfirmed"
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
        <template v-if="stage === 'home'">
          <ActiveTripNotice @snapshot="receiveTrip" />
          <div class="home-shortcuts">
            <button
              :disabled="busy || unresolved"
              @click="openPlaces(selecting)"
            >
              <Location />更多选点方式
            </button>
            <button
              :disabled="busy || locating || unresolved"
              @click="locate()"
            >
              <Aim />{{ locating ? "定位中…" : "定位上车点" }}
            </button>
            <RouterLink to="/passenger/contacts"
              ><Service />安全联系人</RouterLink
            >
          </div>
        </template>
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
        <label v-if="offer" class="pickup-note"
          >上车点碰面说明（选填）
          <input
            v-model="pickupNote"
            :disabled="busy || unresolved"
            maxlength="120"
            placeholder="例如：从地铁 A 口出来，在便利店门前等"
          />
        </label>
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
    <CouponCenter v-if="stage === 'home'" />
  </div>
</template>
<style scoped>
.pickup-note {
  display: grid;
  gap: 0.45rem;
  margin: 0.8rem 0;
  font-size: 0.9rem;
}
.pickup-note input {
  width: 100%;
  box-sizing: border-box;
  font: inherit;
  padding: 0.65rem;
  border: 1px solid #cbd8d4;
  border-radius: 0.5rem;
}
</style>
<style src="../../styles/rider.css"></style>
