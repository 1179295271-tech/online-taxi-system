<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { ArrowRight, Switch } from "@element-plus/icons-vue";
import type { Types } from "../../api/http";
import type { QuoteRequest } from "../../types/passenger";
import { contacts, vehicleTypes, availableCoupons } from "../../api/passenger";
import { presets, samePoint } from "../../components/mapGeometry";
import { useAuth } from "../../stores/auth";
import type { MapStop } from "../../types/passenger";
import MapPicker from "./MapPicker.vue";
import QuoteCard from "./QuoteCard.vue";
import CouponList from "./CouponList.vue";
import { businessTime, reservationMessage } from "./trip";
import { useQuery } from "./useQuery";
import { useBooking } from "./useBooking";
import { useQuote, quoteBody, quoteChange } from "./useQuote";
import ActiveTripNotice from "../../components/ActiveTripNotice.vue";

const props = defineProps<{ reservation?: boolean; regular?: boolean }>();
const auth = useAuth();
const stops = computed(() => (auth.demo && !props.regular ? presets : []));
const origin = ref<MapStop | undefined>(stops.value[0]),
  destination = ref<MapStop | undefined>(stops.value[1]);
const departure = ref(""),
  validation = ref(""),
  vehicle = ref("");
const sameStop = computed(() => samePoint(origin.value, destination.value));
const {
  data: vehicles,
  loading: vehicleLoading,
  failed: vehicleFailed,
  load: loadVehicles,
} = useQuery(async () => (await vehicleTypes()).filter((v) => v.enabled));
watch(vehicles, (items) => {
  vehicle.value = items?.[0]?.id ?? "";
});
const {
  data: list,
  loading: contactLoading,
  failed: contactFailed,
  load: loadContacts,
} = useQuery(contacts);
const quote = useQuote(props.regular ? "AMAP" : "SELF_DIJKSTRA");
const { offer, loading, error, expired, tick, load, reset, confirm } = quote;
const router = useRouter();
const { submit, busy, pending, message, locked } = useBooking(quote, () =>
  auth.user?.role === "PASSENGER" ? auth.user.id : undefined,
);
async function book() {
  if (busy.value) return;
  const submittedId = pending.value?.id ?? offer.value?.quote_id;
  if (!pending.value) {
    if (!ready.value) return;
    confirm();
  }
  const id = props.reservation
    ? await submit("RESERVATION", departure.value + ":00+08:00")
    : await submit();
  if (id) await router.push("/passenger/orders/" + id);
  else if (
    offer.value &&
    offer.value.quote_id !== submittedId &&
    quote.change.value
  )
    bookingChange.value = quote.change.value;
}
let clock: number;
onMounted(() => {
  void loadVehicles();
  void loadContacts();
  clock = window.setInterval(tick, 1000);
  document.addEventListener("visibilitychange", tick);
});
onUnmounted(() => {
  clearCoupons();
  reset();
  window.clearInterval(clock);
  document.removeEventListener("visibilitychange", tick);
});
watch(
  [origin, destination, departure, vehicle, () => props.reservation],
  () => {
    validation.value = "";
    wantsCoupon.value = true;
    preferredCoupon.value = "";
    clearCoupons();
    reset();
  },
  { flush: "sync" },
);
const couponList = ref<Types["AvailablePromotionDTO"][]>([]);
const baseRequest = ref<QuoteRequest>();
const listStatus = ref("");
const bookingChange = ref("");
const selectedCoupon = ref("");
const preferredCoupon = ref("");
const wantsCoupon = ref(true);
const findingCoupons = ref(false);
const ready = computed(
  () =>
    !!offer.value &&
    !loading.value &&
    !expired.value &&
    !findingCoupons.value &&
    (offer.value.promotion_version_id ?? "") === selectedCoupon.value,
);
function toggleCoupon(event: Event) {
  wantsCoupon.value = (event.target as HTMLInputElement).checked;
  selectedCoupon.value = wantsCoupon.value
    ? preferredCoupon.value || couponList.value[0]?.promotion_version_id || ""
    : "";
  void applyCoupon();
}
function selectCoupon(id: string) {
  wantsCoupon.value = true;
  selectedCoupon.value = preferredCoupon.value = id;
  return applyCoupon();
}
let generation = 0;
function clearCoupons() {
  generation++;
  bookingChange.value = "";
  findingCoupons.value = false;
  couponList.value = [];
  baseRequest.value = undefined;
  listStatus.value = selectedCoupon.value = "";
}
async function applyCoupon() {
  if (!baseRequest.value || locked.value) return;
  bookingChange.value = "";
  await load({
    ...baseRequest.value,
    promotion_version_id: selectedCoupon.value || null,
  });
}
async function query() {
  if (
    locked.value ||
    loading.value ||
    !origin.value ||
    !destination.value ||
    !vehicle.value ||
    sameStop.value
  )
    return;
  validation.value = props.reservation
    ? reservationMessage(departure.value)
    : "";
  if (validation.value) return;
  const previous = offer.value;
  clearCoupons();
  const revision = generation;
  findingCoupons.value = true;
  const body = quoteBody(
    origin.value,
    destination.value,
    vehicle.value,
    props.reservation ? departure.value : undefined,
  );
  await load(body);
  if (revision !== generation) return;
  if (!offer.value) {
    findingCoupons.value = false;
    return;
  }
  baseRequest.value = body;
  listStatus.value = "正在查询可用优惠券…";
  try {
    const items = await availableCoupons({
      vehicle_type_id: body.vehicle_type_id,
      fare: offer.value.fare.total,
      departure_at: body.departure_at,
    });
    if (revision !== generation) return;
    couponList.value = [...items].sort(
      (a, b) => Number(b.discount_amount) - Number(a.discount_amount),
    );
    if (
      !items.some((item) => item.promotion_version_id === preferredCoupon.value)
    )
      preferredCoupon.value = "";
    if (items.length && wantsCoupon.value) {
      selectedCoupon.value =
        preferredCoupon.value || couponList.value[0].promotion_version_id;
      await applyCoupon();
      if (revision !== generation) return;
    }
    listStatus.value = items.length ? "" : "本行程暂无可用优惠券";
  } catch {
    if (revision === generation)
      listStatus.value = "优惠券加载失败，可重新获取报价。";
  } finally {
    if (revision === generation) {
      findingCoupons.value = false;
      if (previous && offer.value)
        bookingChange.value = quoteChange(previous, offer.value);
    }
  }
}
function swap() {
  [origin.value, destination.value] = [destination.value, origin.value];
}
function pick(target: "起点" | "终点", place: MapStop) {
  if (locked.value) return;
  if (target === "起点") origin.value = place;
  else destination.value = place;
}
function source(place: MapStop) {
  if (place.source === "PRESET") return "本地预设";
  if (place.source === "MANUAL") return "手动输入";
  return (
    "高德 · " +
    (place.collected_at
      ? businessTime.format(new Date(place.collected_at))
      : "搜索结果")
  );
}
</script>
<template>
  <h1 class="passenger-title">
    {{ reservation ? "预约用车" : "你好，" + auth.user?.display_name }}
  </h1>
  <p v-if="regular" class="panel">
    常规用车 ·
    使用高德实际道路报价，由已审核并出车的司机承接。请选择城市并搜索或点选地点；无可用司机时会等待匹配，不生成模拟司机。
  </p>
  <ActiveTripNotice v-if="regular" />
  <RouterLink v-if="regular && auth.demo" to="/passenger/simulation"
    >单独进入模拟场景 →</RouterLink
  >
  <div class="planner">
    <section class="panel booking">
      <div class="modes" role="group" aria-label="用车方式">
        <RouterLink :to="regular ? '/passenger/book' : '/passenger'"
          >现在出发</RouterLink
        >
        <RouterLink
          :to="
            regular ? '/passenger/book-reservation' : '/passenger/reservation'
          "
          >预约用车</RouterLink
        >
      </div>
      <div v-show="!pending || offer" :inert="locked">
        <h2>行程报价</h2>
        <div class="stops">
          <label
            >起点<select aria-label="起点" v-model="origin">
              <option v-if="!origin" disabled :value="undefined">请选点</option>
              <option
                v-if="origin && origin.source !== 'PRESET'"
                :value="origin"
              >
                {{ origin.name }}
              </option>
              <option v-for="p in stops" :key="p.name" :value="p">
                {{ p.name }}
              </option>
            </select></label
          >
          <button
            class="link"
            aria-label="交换地点"
            :disabled="!origin && !destination"
            @click="swap"
          >
            <Switch />
          </button>
          <label
            >终点<select aria-label="终点" v-model="destination">
              <option v-if="!destination" disabled :value="undefined">
                请选点
              </option>
              <option
                v-if="destination && destination.source !== 'PRESET'"
                :value="destination"
              >
                {{ destination.name }}
              </option>
              <option v-for="p in stops" :key="p.name" :value="p">
                {{ p.name }}
              </option>
            </select></label
          >
        </div>
        <small v-if="origin" class="source"
          >起 · {{ origin.name }} · {{ source(origin)
          }}<span v-if="origin.source !== 'PRESET'">
            ({{ origin.longitude }}, {{ origin.latitude }})</span
          ></small
        >
        <small v-if="destination" class="source"
          >终 · {{ destination.name }} · {{ source(destination)
          }}<span v-if="destination.source !== 'PRESET'">
            ({{ destination.longitude }}, {{ destination.latitude }})</span
          ></small
        >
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
        <p v-if="vehicleLoading" role="status">正在获取车型…</p>
        <p v-else-if="vehicleFailed || !vehicles?.length" role="alert">
          {{ vehicleFailed ? "车型加载失败。" : "暂无可用车型。" }}
          <button class="link" @click="loadVehicles">重试车型</button>
        </p>
        <div v-else class="stops">
          <label
            >可用车型<select aria-label="可用车型" v-model="vehicle">
              <option v-for="v in vehicles" :key="v.id" :value="v.id">
                {{ v.name }}
              </option>
            </select></label
          >
        </div>
        <button
          class="primary"
          :class="{ secondary: !!offer }"
          :disabled="
            findingCoupons ||
            loading ||
            sameStop ||
            !origin ||
            !destination ||
            !vehicle
          "
          @click="query"
        >
          {{
            !origin || !destination
              ? "请先选择起终点"
              : sameStop
                ? "请选择不同的地点"
                : loading
                  ? "正在获取报价…"
                  : error
                    ? "重试报价"
                    : offer
                      ? "重新获取报价"
                      : "获取正式报价"
          }}
        </button>
        <p v-if="error" role="alert" class="error">
          {{ error }}
          <button class="link" @click="loadVehicles">刷新车型</button>
        </p>
        <p v-if="bookingChange && offer" role="status" class="notice">
          {{ bookingChange }}
        </p>
        <QuoteCard v-if="offer" :offer="offer" :expired="expired">
          <div class="coupon" v-if="baseRequest">
            <label v-if="couponList.length" class="coupon-toggle">
              <input
                type="checkbox"
                :checked="!!selectedCoupon"
                :disabled="loading || findingCoupons || locked"
                @change="toggleCoupon"
              />
              使用优惠券
              <span class="coupon-saving" v-if="offer.promotion_version_id"
                >−¥{{ offer.fare.discount }}</span
              >
            </label>
            <small v-if="selectedCoupon">
              {{
                couponList.find(
                  (item) => item.promotion_version_id === selectedCoupon,
                )?.name
              }}
              · 每单限用一张
            </small>
            <CouponList
              v-if="couponList.length"
              :items="couponList"
              :vehicles="vehicles ?? []"
              :selected="selectedCoupon"
              :disabled="loading || findingCoupons || locked"
              @choose="selectCoupon"
            />
            <small v-if="listStatus" role="status">{{ listStatus }}</small>
          </div>
        </QuoteCard>
      </div>
      <div v-if="pending" class="notice" role="status">
        <template v-if="busy">正在提交叫车请求…</template>
        <template v-else>
          上一次叫车结果尚未确认（报价 {{ pending.id }}）。请先
          <RouterLink class="link" to="/passenger/history"
            >查看本人订单</RouterLink
          >，或用原请求重试。
          <button class="primary" @click="book">重试原请求</button>
        </template>
      </div>
      <p v-if="message" class="error" role="alert">
        {{ message }}
        <RouterLink class="link" to="/passenger/history"
          >查看本人订单</RouterLink
        >
      </p>
      <button
        v-if="offer && !pending"
        class="primary"
        :disabled="locked || !ready"
        @click="book"
      >
        {{ reservation ? "预约叫车" : "立即叫车" }}
      </button>
    </section>
    <MapPicker
      :real="regular"
      :inert="locked"
      :origin="origin"
      :destination="destination"
      :stops="stops"
      :offer="offer"
      @pick="pick"
    />
    <section class="panel history">
      <h2>我的行程</h2>
      <RouterLink to="/passenger/history">历史行程 <ArrowRight /></RouterLink>
      <RouterLink v-if="auth.demo && !regular" to="/passenger/orders/example"
        >查看订单详情示例 <ArrowRight
      /></RouterLink>
    </section>
    <section class="panel">
      <h2>紧急联系人</h2>
      <div class="history">
        <RouterLink to="/passenger/contacts"
          >管理紧急联系人 <ArrowRight
        /></RouterLink>
        <RouterLink to="/profile">维护个人资料 <ArrowRight /></RouterLink>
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
.coupon {
  display: grid;
  gap: 4px;
  margin: 12px -5px -5px;
  padding: 8px 10px;
  border-radius: 9px;
  background: #eff6f2;
}
.coupon-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 28px;
  color: #234e3f;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}
.coupon-toggle input {
  width: 16px;
  height: 16px;
  margin: 0;
  accent-color: #146650;
}
.coupon-saving {
  margin-left: auto;
  font:
    600 14px/1.4 "Segoe UI",
    "Microsoft YaHei",
    sans-serif;
  font-variant-numeric: tabular-nums;
}
.coupon small {
  font-size: 12px;
  color: #51675d;
  margin: 0;
}
.coupon-toggle ~ small {
  padding-left: 24px;
}

.planner > .panel {
  padding: clamp(16px, 2vw, 22px);
  border-radius: 14px;
  border-color: #dae4de;
}
.planner :deep(h2) {
  font-size: 16px;
  letter-spacing: 0;
  line-height: 1.45;
}
.planner .booking .primary {
  height: 44px;
  border-radius: 9px;
  font-size: 14px;
}
.planner .booking .secondary {
  color: #325c4c;
  background: #f5f8f6;
  border: 1px solid #d4e1d9;
}
h1.passenger-title {
  font-size: clamp(20px, 2vw, 24px);
  line-height: 1.35;
  margin-bottom: 18px;
}
.planner .stops select,
.planner .time input {
  height: 40px;
  border-radius: 8px;
}
.planner .stops button {
  height: 40px;
}
.planner .source {
  font-size: 12px;
}
h1,
.panel p {
  overflow-wrap: anywhere;
}
.planner {
  align-items: start;
  display: grid;
  grid-template-columns: minmax(0, 4fr) minmax(0, 5.3fr);
  gap: 16px;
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
  padding: 7px 0;
  font-size: 14px;
  text-decoration: none;
  box-shadow: none;
}
.modes .router-link-exact-active {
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
.notice {
  margin: 12px 0;
  padding: 12px;
  background: #fff5df;
  border-radius: 12px;
  color: #754417;
  overflow-wrap: anywhere;
}
.primary {
  margin-top: 15px;
}
.panel .error,
.time input[aria-invalid="true"] + span {
  color: #aa3928;
}
.source,
.note {
  overflow-wrap: anywhere;
  color: #526861;
  font-size: 13px;
}
.note {
  margin-top: 10px;
  text-align: center;
}
@media (max-width: 420px) {
  .booking {
    padding: 16px;
  }
  .stops {
    gap: 7px;
  }
  .stops select {
    padding: 0 6px;
  }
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
    align-items: start;
    grid-template-columns: minmax(0, 1fr);
    gap: 14px;
  }
}
</style>
