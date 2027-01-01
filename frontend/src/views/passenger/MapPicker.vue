<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Aim, Search } from "@element-plus/icons-vue";
import { mapPort } from "../../api/map";
import { locationError } from "../../components/location";
import TripMap from "../../components/TripMap.vue";
import { samePoint } from "../../components/mapGeometry";
import type { Offer } from "./useQuote";
import type { MapStop, Point } from "../../types/passenger";
import { businessTime } from "./trip";
import { useQuery } from "./useQuery";
import SavedPlaces from "../../components/SavedPlaces.vue";
import { useNearbyVehicles } from "../../composables/nearbyVehicles";

const props = defineProps<{
  origin?: MapStop;
  destination?: MapStop;
  stops: MapStop[];
  offer?: Offer;
  real?: boolean;
}>();
const emit = defineEmits<{ pick: [target: "起点" | "终点", place: MapStop] }>();
const nearby = useNearbyVehicles(() => (props.real ? props.origin : undefined));
const selecting = ref<"起点" | "终点">("起点");
const keyword = ref(""),
  region = ref(""),
  hint = ref(""),
  locating = ref(false);
const {
  data: results,
  loading,
  failed,
  load,
  reset,
} = useQuery(() => mapPort.search(keyword.value.trim(), region.value.trim()));
const local = computed(() =>
  keyword.value.trim()
    ? props.stops.filter((p) => p.name.includes(keyword.value.trim()))
    : [],
);
const reference = useQuery(() =>
  mapPort.reference_driving(props.origin!, props.destination!),
);
const { data: guide, loading: guiding, failed: guideFailed } = reference;
const longitude = ref<number | "">(""),
  latitude = ref<number | "">("");
function manual() {
  if (longitude.value === "" || latitude.value === "") return;
  select({
    name: "手选地点",
    coord_system: "GCJ02",
    longitude: longitude.value,
    latitude: latitude.value,
    source: "MANUAL",
    node_id: null,
  });
  longitude.value = latitude.value = "";
}
let revision = 0;
function cancelPoint() {
  revision++;
  locating.value = false;
  hint.value = "";
}
watch([keyword, region], reset);
watch([() => props.origin, () => props.destination], () => {
  reference.reset();
  cancelPoint();
});
watch(selecting, cancelPoint, { flush: "sync" });
function select(place: MapStop) {
  cancelPoint();
  emit("pick", selecting.value, place);
  if (selecting.value === "起点") selecting.value = "终点";
  keyword.value = "";
  reset();
}
async function resolve(point?: Point) {
  const current = ++revision;
  locating.value = true;
  hint.value = point ? "正在查询地址…" : "正在获取位置…";
  try {
    const position = point ? null : await mapPort.locate();
    if (current !== revision) return;
    const result = await mapPort.reverse_geocode(position ?? point!);
    if (current !== revision) return;
    const name = result.address?.slice(0, 100) || "选定位置";
    select({
      ...result,
      name,
      node_id: null,
      collected_at: position?.collected_at ?? new Date().toISOString(),
    });
  } catch (error) {
    if (current === revision)
      hint.value = point
        ? "高德地址查询失败，已保留原选点。"
        : locationError(error).replace("上车点", selecting.value);
  } finally {
    if (current === revision) locating.value = false;
  }
}
</script>
<template>
  <section class="panel picker">
    <div class="row">
      <h2>地图选点</h2>
      <div class="target" role="group" aria-label="选择起点或终点">
        <button
          v-for="target in ['起点', '终点'] as const"
          :key="target"
          :aria-pressed="selecting === target"
          @click="selecting = target"
        >
          {{ target }}
        </button>
      </div>
    </div>
    <form @submit.prevent="keyword.trim() && !loading && load()">
      <input
        v-model="region"
        maxlength="40"
        placeholder="城市"
        aria-label="城市（可选）"
      />
      <input
        v-model="keyword"
        maxlength="80"
        :placeholder="'搜索' + selecting + '名称'"
        aria-label="地点名称"
      />
      <button
        class="link"
        :disabled="loading || !keyword.trim()"
        aria-label="搜索地点"
      >
        <Search />
      </button>
    </form>
    <div
      v-if="loading || failed || results || local.length"
      class="results"
      aria-live="polite"
    >
      <p v-if="loading">正在搜索…</p>
      <p v-if="failed">
        高德搜索不可用，{{
          stops.length ? "可选本地预设或稍后重试。" : "请稍后重试。"
        }}
      </p>
      <p v-if="results && !results.length">
        高德未找到相关地点，请更换关键词。
      </p>
      <button
        v-for="(place, i) in [...local, ...(results ?? [])]"
        :key="i"
        @click="select(place)"
      >
        {{ place.name }} · {{ place.source === "PRESET" ? "本地预设" : "高德" }}
        <small v-if="place.address">{{ place.address }}</small>
      </button>
    </div>
    <div class="row location">
      <button class="link" :disabled="locating" @click="resolve()">
        <Aim /> 获取定位
      </button>
      <small>授权后由高德转换坐标、查询地址</small>
    </div>
    <p v-if="hint" role="status">{{ hint }}</p>
    <details class="manual">
      <summary>手动输入 GCJ02 坐标</summary>
      <form @submit.prevent="manual">
        <input
          v-model.number="longitude"
          type="number"
          step="any"
          min="-180"
          max="180"
          required
          placeholder="经度"
          aria-label="经度"
        />
        <input
          v-model.number="latitude"
          type="number"
          step="any"
          min="-90"
          max="90"
          required
          placeholder="纬度"
          aria-label="纬度"
        />
        <button class="link">设为{{ selecting }}</button>
      </form>
    </details>
    <p v-if="real && origin" role="status">
      {{
        nearby.error.value ||
        `周围${(nearby.data.value?.radius_m ?? 5000) / 1000}公里内 ${nearby.vehicles.value.length} 辆真实空闲车`
      }}
      · 只显示有效定位，车辆标记为近似位置。
    </p>
    <TripMap
      :auto-load="!stops.length"
      :stops="stops"
      :drivers="real ? nearby.vehicles.value : undefined"
      :origin="offer?.origin ?? origin"
      :destination="offer?.destination ?? destination"
      :route="offer?.route.polyline"
      :reference="guide?.polyline"
      :selecting="selecting"
      @pick="select"
      @point="resolve"
    />
    <SavedPlaces
      :place="selecting === '起点' ? origin : destination"
      :city="region || undefined"
      selectable
      @pick="
        (place) =>
          select({
            ...place,
            node_id: null,
            coord_system: 'GCJ02',
            source: 'AMAP',
          })
      "
    />
    <div class="row guide">
      <span v-if="offer" class="solid"
        >实线 ·
        {{
          offer.route.source === "AMAP" ? "高德道路行程路线" : "自主送达路线"
        }}</span
      >
      <span v-else>点选{{ selecting }}，也可搜索地点</span>
      <button
        class="link"
        :disabled="
          !origin || !destination || samePoint(origin, destination) || guiding
        "
        @click="reference.load"
      >
        {{ guiding ? "查询中…" : "高德参考路线" }}
      </button>
    </div>
    <p v-if="guideFailed" role="status">
      未获取到高德参考路线，可单独获取正式报价。
    </p>
    <p v-if="guide" class="reference" role="status">
      虚线 · 高德参考 {{ guide.distance_m }} 米，约
      {{ Math.ceil(guide.duration_s / 60) }} 分钟。仅供参考，不参与计价。
      <small
        >北京时间
        {{ businessTime.format(new Date(guide.updated_at)) }} 更新</small
      >
      <button class="link" @click="reference.reset">收起参考路线</button>
    </p>
  </section>
</template>
<style scoped>
.picker {
  font-size: 14px;
  min-width: 0;
}
.row,
form,
.target {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.target {
  background: #f0f5f2;
  border-radius: 10px;
  padding: 3px;
  gap: 0;
}
.target button {
  border-radius: 8px;
  min-height: 34px;
  padding: 0 13px;
}
.target button[aria-pressed="true"] {
  background: #106451;
  color: white;
}
form {
  border: 1px solid #d2dbd7;
  border-radius: 12px;
  margin-top: 14px;
  padding: 0 8px;
  gap: 4px;
  flex-wrap: nowrap;
}
input {
  width: 100%;
  min-width: 0;
  padding: 5px;
  border: 0;
  color: #1d4b40;
}
input:first-child {
  flex: 0 0 24%;
  border-right: 1px solid #d2dbd7;
}
form button {
  min-width: 34px;
  height: 44px;
}
.results {
  max-height: 168px;
  overflow: auto;
}
.results button {
  display: block;
  text-align: left;
  padding: 10px;
  width: 100%;
  border-bottom: 1px solid #e1e9e7;
  overflow-wrap: anywhere;
}
.results button:hover {
  background: #edf4f0;
}
.location {
  margin: 12px 0 6px;
}
small {
  display: block;
  font-size: 12px;
  color: #59706a;
}
.guide {
  font-size: 13px;
  color: #526861;
}
.solid {
  color: #106451;
  font-weight: 600;
}
.panel p.reference {
  color: #485eb0;
  font-size: 13px;
}
@media (max-width: 420px) {
  .picker {
    padding: 16px;
  }
}
.manual {
  font-size: 13px;
  color: #526861;
  margin-bottom: 14px;
}
.manual summary {
  cursor: pointer;
}
.manual form input {
  flex: 1;
}
.manual button {
  flex-shrink: 0;
}
</style>
