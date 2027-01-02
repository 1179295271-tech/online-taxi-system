<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import type { MapStop, Point } from "../types/passenger";
import { mapPort } from "../api/map";
import { mapImage } from "../api/http";
import { useAuth } from "../stores/auth";
import { samePoint, viewport, camera, imagePlacement } from "./mapGeometry";
import { useMapNavigation } from "../composables/mapNavigation";
import { cachedFrame, covers } from "../composables/mapFrames";
import { decodeMapImage, useMapFrame } from "../composables/mapPresentation";
import MapVehicle from "./MapVehicle.vue";

const props = defineProps<{
  origin?: Point;
  destination?: Point;
  pickupOnly?: boolean;
  route?: Point[];
  travelledPaths?: Point[][];
  reference?: Point[];
  stops?: MapStop[];
  selecting?: "起点" | "终点";
  drivers?: {
    id: string;
    name: string;
    paired?: boolean;
    heading?: number;
    position: Point;
    state: "IDLE" | "BUSY" | "OFFERED" | "OFFLINE";
  }[];
  autoLoad?: boolean;
  immersive?: boolean;
  wide?: boolean;
  position?: Point;
  positionStale?: boolean;
  cameraKey?: string;
  followVehicle?: boolean;
  cityCenter?: Point;
  cityLabel?: string;
}>();
const emit = defineEmits<{
  pick: [stop: MapStop];
  point: [point: Point];
  inspect: [];
}>();
const auth = useAuth();
const mapElement = ref<HTMLElement>();
const size = ref({ width: 640, height: 400 });
let observer: ResizeObserver | undefined;
onMounted(() => {
  if (!props.immersive || !mapElement.value) return;
  observer = new ResizeObserver(([entry]) => {
    const { width, height } = entry!.contentRect;
    if (!width || !height) return;
    const scale = Math.min((props.wide ? 960 : 640) / width, 1024 / height, 1);
    size.value = {
      width: Math.max(100, Math.round(width * scale)),
      height: Math.max(100, Math.round(height * scale)),
    };
  });
  observer.observe(mapElement.value);
});
onUnmounted(() => observer?.disconnect());
const online = ref(!!props.autoLoad),
  image = ref(""),
  loading = ref(false),
  failed = ref(false);
const compact = computed(
  () =>
    !online.value &&
    !!props.stops?.length &&
    [props.origin, props.destination].every(
      (p) => !p || props.stops?.some((s) => samePoint(p, s)),
    ) &&
    (!props.reference?.length ||
      viewport([...props.stops, ...props.reference]).zoom >= 15),
);
const fitted = computed(() =>
  viewport(
    [
      ...(compact.value ? (props.stops ?? []) : []),
      ...(props.origin ? [props.origin] : []),
      ...(props.destination ? [props.destination] : []),
      ...(props.position ? [props.position] : []),
      ...(props.route ?? []),
      ...(props.travelledPaths ?? []).flat(),
      ...(props.reference ?? []),
      ...(props.drivers?.length && !props.origin
        ? [...(props.stops ?? []), ...props.drivers.map((d) => d.position)]
        : []),
    ],
    0,
    size.value.width,
    size.value.height,
  ),
);
const initialFrame = computed(() =>
  props.origin && !props.destination && !props.pickupOnly
    ? camera(
        props.origin,
        props.immersive ? 15 : fitted.value.zoom,
        size.value.width,
        size.value.height,
      )
    : props.cityCenter && !props.origin && !props.destination
      ? camera(props.cityCenter, 13, size.value.width, size.value.height)
      : fitted.value,
);
const stableFrame = useMapFrame(initialFrame, () => props.cameraKey);
const navigation = useMapNavigation(stableFrame);
const { view, dragging } = navigation;
const loadedFrame = ref<ReturnType<typeof camera>>();
const imageTransform = computed(() => {
  if (!loadedFrame.value) return undefined;
  const placement = imagePlacement(view.value, loadedFrame.value);
  return {
    left: `${(placement.left / size.value.width) * 100}%`,
    top: `${(placement.top / size.value.height) * 100}%`,
    width: `${(placement.width / size.value.width) * 100}%`,
    height: `${(placement.height / size.value.height) * 100}%`,
  };
});
const bounds = computed(() =>
  online.value
    ? JSON.stringify([view.value.center, view.value.zoom, size.value])
    : "",
);
const frames = new Map<
  string,
  { url: string; frame: ReturnType<typeof camera> }
>();
let sequence = 0;
const retryCount = ref(0);
function retryMap() {
  if (loading.value) return;
  online.value = true;
  retryCount.value++;
}
watch(
  [bounds, dragging, retryCount],
  ([key, moving], _, onCleanup) => {
    const current = ++sequence;
    let cancelled = false;
    loading.value = !!key;
    if (!key) {
      loading.value = false;
      frames.forEach(({ url }) => URL.revokeObjectURL(url));
      frames.clear();
      image.value = "";
      loadedFrame.value = undefined;
      return;
    }
    if (
      moving ||
      (loadedFrame.value && covers(loadedFrame.value, view.value))
    ) {
      loading.value = false;
      return;
    }
    const frame = camera(
      view.value.center,
      view.value.zoom,
      Math.min(1024, size.value.width + 320),
      Math.min(1024, size.value.height + 320),
    );
    const frameKey = JSON.stringify([
      frame.center,
      frame.zoom,
      frame.width,
      frame.height,
    ]);
    const saved = cachedFrame(frames, frameKey, view.value);
    if (saved) {
      image.value = saved.url;
      loadedFrame.value = saved.frame;
      loading.value = false;
      failed.value = false;
      return;
    }
    const timer = window.setTimeout(
      async () => {
        try {
          const blob =
            auth.user?.role === "ADMIN"
              ? await mapImage(
                  {
                    ...frame.center,
                    zoom: frame.zoom,
                    width: frame.width,
                    height: frame.height,
                  },
                  true,
                )
              : await mapPort.static_map(frame.center, frame.zoom, {
                  width: frame.width,
                  height: frame.height,
                });
          if (cancelled || current !== sequence) return;
          const url = await decodeMapImage(blob);
          if (cancelled || current !== sequence) {
            URL.revokeObjectURL(url);
            return;
          }
          frames.set(frameKey, { url, frame });
          if (frames.size > 16) {
            const oldest = frames.keys().next().value!;
            URL.revokeObjectURL(frames.get(oldest)!.url);
            frames.delete(oldest);
          }
          image.value = url;
          loadedFrame.value = frame;
          failed.value = false;
        } catch {
          if (!cancelled && current === sequence) failed.value = true;
        } finally {
          if (!cancelled && current === sequence) loading.value = false;
        }
      },
      image.value ? 80 : 0,
    );
    onCleanup(() => {
      cancelled = true;
      window.clearTimeout(timer);
    });
  },
  { immediate: true },
);
onUnmounted(() => {
  sequence++;
  frames.forEach(({ url }) => URL.revokeObjectURL(url));
});
watch(
  () =>
    props.cameraKey ??
    JSON.stringify([
      props.origin,
      props.destination,
      props.route,
      props.cityCenter,
    ]),
  () => navigation.reset(),
);
const following = ref(true);
watch(
  () => props.cameraKey,
  () => {
    following.value = true;
  },
);
watch(
  [
    () => props.cameraKey,
    () => props.position,
    () => props.positionStale,
    following,
  ],
  () => {
    if (
      props.followVehicle &&
      following.value &&
      props.position &&
      !props.positionStale &&
      !dragging.value
    )
      navigation.centerOn(props.position);
  },
  { immediate: true },
);
let suppressClick = false;
function local(event: { clientX: number; clientY: number }) {
  const box = mapElement.value!.getBoundingClientRect();
  return {
    x: (size.value.width * (event.clientX - box.left)) / box.width,
    y: (size.value.height * (event.clientY - box.top)) / box.height,
  };
}
function pointerDown(event: PointerEvent) {
  if (event.button !== 0 || (event.target as Element).closest("button")) return;
  mapElement.value?.setPointerCapture(event.pointerId);
  navigation.begin(event.pointerId, local(event));
}
function pointerMove(event: PointerEvent) {
  navigation.move(event.pointerId, local(event));
}
function pointerEnd(event: PointerEvent) {
  suppressClick = navigation.end(event.pointerId);
  if (suppressClick && props.followVehicle) following.value = false;
  if (mapElement.value?.hasPointerCapture(event.pointerId))
    mapElement.value.releasePointerCapture(event.pointerId);
}
let wheelAt = 0;
function wheel(event: WheelEvent) {
  if (Date.now() - wheelAt < 120) return;
  wheelAt = Date.now();
  navigation.zoomBy(event.deltaY < 0 ? 1 : -1, local(event));
}
function zoomBy(delta: number) {
  navigation.zoomBy(delta);
}
function recenter() {
  if (props.followVehicle && props.position) {
    following.value = true;
    navigation.centerOn(props.position);
  } else navigation.reset(props.origin);
}
const canPick = computed(() => !!image.value);
defineExpose({ recenter, canPick });
watch(
  () => props.autoLoad,
  (value) => {
    if (value) online.value = true;
  },
);
function fallback() {
  failed.value = true;
  online.value = false;
}
function toggle() {
  failed.value = false;
  navigation.reset();
  online.value = !online.value;
}
function path(points: Point[]) {
  return points
    .map((p) => {
      const { x, y } = view.value.pixel(p);
      return x + "," + y;
    })
    .join(" ");
}
function pick(event: MouseEvent) {
  if (suppressClick) {
    suppressClick = false;
    return;
  }
  if (!props.selecting) {
    if (!(event.target as Element).closest("button")) emit("inspect");
    return;
  }
  if (!image.value && (!props.drivers || props.cityLabel)) return;
  const { x, y } = local(event);
  const point = view.value.point(x, y);
  // 缓存底图平移后可能只覆盖部分窗口，空白区域没有可供乘客核对的地点。
  if (image.value && loadedFrame.value) {
    const frame = loadedFrame.value;
    const pixel = frame.pixel(point);
    if (
      pixel.x < 0 ||
      pixel.y < 0 ||
      pixel.x >= frame.width ||
      pixel.y >= frame.height
    )
      return;
  }
  emit("point", point);
}
const pins = computed(() =>
  (props.immersive
    ? []
    : compact.value || props.drivers
      ? (props.stops ?? [])
      : []
  ).map((stop) => ({
    stop,
    ...view.value.pixel(stop),
  })),
);
const markers = computed(() =>
  [props.origin, props.destination].map((p, i) =>
    p
      ? {
          ...view.value.pixel(p),
          label: i ? "终" : props.pickupOnly ? "上车点" : "起",
        }
      : null,
  ),
);
const streetPins = computed(() =>
  (props.stops ?? []).slice(0, 9).map((p) => view.value.pixel(p)),
);
</script>
<template>
  <div class="tools" v-if="!immersive">
    <span
      >{{
        online
          ? "高德地图"
          : drivers
            ? "城市模拟示意图"
            : compact
              ? "校园预设示意图"
              : "坐标示意图"
      }}
      · GCJ02</span
    >
    <button class="link" @click="toggle">
      {{ online ? "返回示意图" : "加载高德底图" }}
    </button>
  </div>
  <div
    ref="mapElement"
    class="map"
    :class="{
      interactive: image && selecting,
      immersive,
      dragging,
      'coordinate-backdrop': !!cityLabel && !image,
    }"
    @pointerdown="pointerDown"
    @pointermove="pointerMove"
    @pointerup="pointerEnd"
    @pointercancel="pointerEnd"
    @lostpointercapture="pointerEnd"
    @wheel.prevent="wheel"
    @dblclick.prevent="navigation.zoomBy(1, local($event))"
    @click="pick"
    role="group"
    :aria-label="selecting ? '在地图上选择' + selecting : '行程路线'"
  >
    <img
      v-if="image"
      :src="image"
      :style="imageTransform"
      draggable="false"
      alt="高德地图"
      @error="fallback"
    />
    <svg
      :viewBox="`0 0 ${size.width} ${size.height}`"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <g v-if="!image && !cityLabel">
        <defs>
          <pattern
            id="blocks"
            width="86"
            height="68"
            patternUnits="userSpaceOnUse"
          >
            <rect x="4" y="4" width="78" height="60" rx="8" fill="#e1eee5" />
            <path
              d="M18 20H47M63 20V48H22V36"
              fill="none"
              stroke="#ccdfd5"
              stroke-width="10"
              stroke-linejoin="round"
            />
          </pattern>
        </defs>
        <rect :width="size.width" :height="size.height" fill="url(#blocks)" />
        <g v-if="compact">
          <path
            d="M-14 72Q88 155 206 80T368 12"
            fill="none"
            stroke="#acddd9"
            stroke-width="38"
          />
          <rect x="504" y="26" width="114" height="95" rx="18" fill="#bcdcae" />
          <rect
            x="523"
            y="41"
            width="76"
            height="65"
            rx="30"
            stroke="#f8fbe1"
            stroke-width="7"
            fill="none"
          />
          <path
            v-for="(pin, i) in immersive ? streetPins : pins"
            :key="i"
            :d="
              'M0 ' +
              pin.y +
              'H' +
              size.width +
              'M' +
              pin.x +
              ' 0V' +
              size.height
            "
            stroke="#fffdf6"
            stroke-width="15"
          />
        </g>
      </g>
      <polyline
        v-if="route?.length"
        :points="path(route)"
        fill="none"
        stroke="white"
        stroke-width="11"
        stroke-linejoin="round"
      />
      <polyline
        v-if="route?.length"
        :points="path(route)"
        fill="none"
        stroke="#106451"
        stroke-width="7"
        stroke-linejoin="round"
      />
      <polyline
        v-for="(segment, index) in travelledPaths"
        :key="index"
        :points="path(segment)"
        fill="none"
        stroke="#92d5a5"
        stroke-width="7"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-label="已行驶路段"
      />
      <polyline
        v-if="reference?.length"
        :points="path(reference)"
        fill="none"
        stroke="#485eb0"
        stroke-width="4"
        stroke-dasharray="10 7"
      />
    </svg>
    <template v-if="!compact || immersive">
      <template v-for="marker in markers" :key="marker?.label">
        <span
          v-if="marker"
          class="endpoint-marker"
          :class="{ destination: marker.label === '终', pickup: pickupOnly }"
          :style="{
            left: (marker.x / size.width) * 100 + '%',
            top: (marker.y / size.height) * 100 + '%',
          }"
          :aria-label="
            pickupOnly ? '上车点' : marker.label === '起' ? '起点' : '终点'
          "
          >{{ marker.label }}</span
        >
      </template>
    </template>
    <slot name="overlay" />
    <MapVehicle
      v-if="position"
      :position="position"
      :frame="view"
      :stale="positionStale"
    >
      <div
        class="live-driver"
        :class="{ stale: positionStale }"
        role="img"
        :aria-label="positionStale ? '司机位置已过期' : '司机当前位置'"
      >
        车
      </div>
    </MapVehicle>
    <div class="map-controls" @pointerdown.stop @click.stop>
      <button
        aria-label="放大地图"
        :disabled="view.zoom >= 17"
        @click="zoomBy(1)"
      >
        +</button
      ><button
        aria-label="缩小地图"
        :disabled="view.zoom <= 1"
        @click="zoomBy(-1)"
      >
        −</button
      ><button
        :aria-label="followVehicle ? '跟随车辆' : '回到上车点'"
        :title="followVehicle ? '跟随车辆' : '回到上车点'"
        @click="recenter"
      >
        ◎
      </button>
    </div>
    <div
      v-if="cityLabel && !image && !origin && !destination"
      class="map-empty"
      role="status"
    >
      <span class="map-compass" aria-hidden="true">⌖</span>
      <b>{{ cityLabel }}</b>
      <span>{{
        loading ? "正在加载城市地图…" : "底图暂不可用，可从常用地址或坐标选点"
      }}</span>
      <button
        v-if="failed && !loading"
        class="map-retry"
        @pointerdown.stop
        @click.stop="retryMap"
      >
        重新加载底图
      </button>
    </div>
    <span
      v-if="
        (loading || failed) && !(cityLabel && !image && !origin && !destination)
      "
      class="map-loading-note"
      role="status"
      >{{ loading ? "正在更新地图…" : "底图加载失败，当前标记仍可浏览" }}</span
    >
    <MapVehicle
      v-for="car in drivers"
      :key="car.id"
      :position="car.position"
      :frame="view"
      :stale="car.state === 'OFFLINE'"
      ><div
        class="fleet-car"
        :class="[car.state.toLowerCase(), { 'paired-car': car.paired }]"
        :title="car.name + ' · ' + car.state"
      >
        <svg
          viewBox="0 0 32 32"
          :style="{ transform: 'rotate(' + (car.heading ?? 0) + 'deg)' }"
        >
          <rect
            x="8"
            y="3"
            width="16"
            height="26"
            rx="6"
            fill="currentColor"
            stroke="white"
            stroke-width="2"
          />
          <path
            d="M10 10q6-3 12 0l-2 5h-8zM12 21h8l2 3q-6 3-12 0z"
            fill="#324e60"
          />
          <path
            d="M10 6l3-1m6 0 3 1"
            stroke="#fff4b5"
            stroke-width="2"
            stroke-linecap="round"
          />
          <path d="M10 26l3 1m6 0 3-1" stroke="#d95343" stroke-width="1.5" />
          <path
            d="M5 10v5m22-5v5"
            stroke="#243c47"
            stroke-width="3"
            stroke-linecap="round"
          />
        </svg>
        <span>{{ car.paired ? "体验司机" : car.name }}</span>
      </div>
    </MapVehicle>
    <button
      v-for="{ stop, x, y } in pins"
      :key="stop.name"
      class="pin"
      :class="{
        start: samePoint(stop, origin),
        end: samePoint(stop, destination),
      }"
      :style="{
        left: (x / size.width) * 100 + '%',
        top: (y / size.height) * 100 + '%',
      }"
      :aria-label="'选为' + selecting + '：' + stop.name"
      @click.stop="emit('pick', stop)"
    >
      <span>{{ stop.name }}</span>
    </button>
  </div>
  <div v-if="online && !immersive" class="tools">
    <span
      >{{
        loading
          ? "正在加载底图…"
          : selecting
            ? "点击地图选择" + selecting
            : "高德地图"
      }}
      · {{ view.zoom }} 级</span
    >
    <div>
      <button
        class="link zoom"
        :disabled="loading || view.zoom <= 1"
        @click="zoomBy(-1)"
        aria-label="缩小"
      >
        −
      </button>
      <button
        class="link zoom"
        :disabled="loading || view.zoom >= 17"
        @click="zoomBy(1)"
        aria-label="放大"
      >
        +
      </button>
    </div>
  </div>
  <p v-if="failed && !immersive" role="status">
    高德底图更新失败，已保留原有地图和选点，可重新加载。
  </p>
</template>
<style scoped>
.map {
  position: relative;
  background: #f8faf2;
  border-radius: 13px;
  overflow: hidden;
  margin: 12px 0;
  width: 100%;
  aspect-ratio: 1.6;
  container-type: inline-size;
  touch-action: none;
  user-select: none;
  cursor: grab;
}
.endpoint-marker {
  position: absolute;
  z-index: 2;
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  box-sizing: border-box;
  transform: translate(-50%, -50%);
  pointer-events: none;
  border: 2px solid white;
  border-radius: 50%;
  background: #106451;
  color: white;
  font-family: inherit;
  font-weight: 600;
  font-size: 12px;
  line-height: 1;
  box-shadow: 0 1px 4px #14372840;
}
.endpoint-marker.pickup {
  width: auto;
  padding: 0 6px;
  border-radius: 6px;
  transform: translate(-50%, calc(-100% - 12px));
}
.endpoint-marker.pickup::after {
  content: "";
  position: absolute;
  top: 100%;
  left: calc(50% - 4px);
  border: 4px solid transparent;
  border-top-color: #106451;
}
.endpoint-marker.destination {
  background: #a45214;
}
.map.immersive {
  height: 100%;
  margin: 0;
  border-radius: 0;
  aspect-ratio: auto;
}
.immersive .fleet-car span {
  display: none;
}
.immersive .paired-car span {
  display: block;
  position: absolute;
  top: 100%;
  left: 50%;
  transform: translateX(-50%);
  color: #78401d;
}
.fleet-car.paired-car {
  color: #f28b3c;
  z-index: 3;
}
.immersive .fleet-car {
  margin: 0 !important;
}
.fleet-car {
  position: absolute;
  left: 0;
  top: 0;
  transform: translate(-50%, -50%);
  color: #263d4b;
  pointer-events: none;
  z-index: 2;
}
.fleet-car svg {
  position: static;
  width: 29px;
  height: 29px;
  filter: drop-shadow(0 2px 3px #18344240);
}
.fleet-car span {
  display: block;
  font-size: 10px;
  white-space: nowrap;
  background: #ffffffeb;
  border-radius: 4px;
  padding: 0 3px;
}
.fleet-car.offered {
  color: #f27922;
}
.fleet-car.busy {
  color: #167c66;
}
.fleet-car.offline {
  opacity: 0.35;
}
.map.dragging {
  cursor: grabbing;
}
.live-driver {
  position: absolute;
  left: 0;
  top: 0;
  z-index: 3;
  transform: translate(-50%, -50%);
  background: #2084db;
  color: white;
  border: 3px solid white;
  box-shadow: 0 0 0 8px #2084db22;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 13px;
  pointer-events: none;
}
.live-driver.stale {
  background: #7d8790;
  box-shadow: none;
}
.map-controls {
  position: absolute;
  z-index: 4;
  right: 12px;
  top: 80px;
  display: grid;
  border-radius: 10px;
  overflow: hidden;
  box-shadow: 0 3px 14px #263e4c15;
}
.map-controls button {
  display: grid;
  place-items: center;
  background: #fff;
  color: #37596c;
  width: 36px;
  height: 36px;
  font-size: 22px;
  border-bottom: 1px solid #eee;
}
.map-loading-note {
  position: absolute;
  left: 12px;
  top: 52px;
  background: #ffffffeb;
  border-radius: 6px;
  font-size: 11px;
  color: #8c754c;
  padding: 3px 8px;
  pointer-events: none;
}
.map.interactive {
  cursor: crosshair;
}
.map > svg,
.map > img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
}
.pin {
  position: absolute;
  transform: translate(-50%, -100%);
  padding: 0 0 1.5cqw;
  white-space: nowrap;
  font-weight: 600;
  font-size: clamp(10px, 3.4cqw, 14px);
}
.map:has(.fleet-car) .pin {
  font-size: clamp(9px, 2.2cqw, 12px);
}
.pin span {
  display: block;
  background: #fff;
  color: #15453d;
  padding: 0.6cqw 1.45cqw;
  border-radius: 8px;
  box-shadow: 0 2px 7px #15362920;
}
.pin:after {
  content: "";
  position: absolute;
  bottom: -1.2cqw;
  left: 50%;
  transform: translateX(-50%);
  width: 1.8cqw;
  height: 1.8cqw;
  border-radius: 50%;
  border: 2px solid white;
  background: #487367;
  box-shadow: 0 1px 4px #163b3255;
}
.start span,
.start:after {
  background: #106451;
  color: white;
}
.end:not(.start) span,
.end:not(.start):after {
  background: #fbd076;
  color: #583300;
}
.tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  flex-wrap: wrap;
  color: #536a64;
  font-size: 13px;
}
.zoom {
  width: 36px;
  font-size: 20px;
  background: #edf4f0;
  border-radius: 8px;
  margin-left: 4px;
}

.map.coordinate-backdrop {
  background-color: #eef3ef;
  background-image:
    linear-gradient(90deg, #c3d4c552 1px, transparent 1px),
    linear-gradient(#c3d4c552 1px, transparent 1px),
    radial-gradient(ellipse at 74% 40%, #fbfaf3 0%, #edf4ee 46%, #e1ece7 100%);
  background-size:
    38px 38px,
    38px 38px,
    100% 100%;
}
.map-empty {
  position: absolute;
  pointer-events: none;
  left: 69%;
  top: 43%;
  transform: translate(-50%, -50%);
  display: grid;
  justify-items: center;
  text-align: center;
  gap: 8px;
  color: #53685f;
}
.map-empty b {
  font-size: 19px;
  color: #334b40;
}
.map-empty > span:not(.map-compass) {
  font-size: 12px;
}
.map-retry {
  pointer-events: auto;
  padding: 5px 10px;
  font-size: 12px;
  color: #3f6654;
  background: #ffffffeb;
  border: 1px solid #ccdcd1;
  border-radius: 8px;
}
.map-compass {
  display: grid;
  place-items: center;
  width: 52px;
  height: 52px;
  border-radius: 50%;
  background: #fff;
  border: 1px solid #d4dfd8;
  box-shadow: 0 0 0 12px #ecf2eb;
  font-size: 32px;
  color: #648675;
  margin-bottom: 8px;
}
@media (max-width: 760px) {
  .map-empty {
    left: 50%;
    top: 47%;
    width: 70%;
  }
}
</style>
