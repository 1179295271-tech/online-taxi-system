<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import type { MapStop, Point } from "../types/passenger";
import { mapPort } from "../api/map";
import { samePoint, viewport } from "./mapGeometry";
import type { CityDriver } from "../api/city";

const props = defineProps<{
  origin?: Point;
  destination?: Point;
  route?: Point[];
  reference?: Point[];
  stops?: MapStop[];
  selecting?: "起点" | "终点";
  drivers?: CityDriver[];
  autoLoad?: boolean;
  immersive?: boolean;
}>();
const emit = defineEmits<{ pick: [stop: MapStop]; point: [point: Point] }>();
const mapElement = ref<HTMLElement>();
const size = ref({ width: 640, height: 400 });
let observer: ResizeObserver | undefined;
onMounted(() => {
  if (!props.immersive || !mapElement.value) return;
  observer = new ResizeObserver(([entry]) => {
    const { width, height } = entry!.contentRect;
    if (!width || !height) return;
    const scale = Math.min(640 / width, 1024 / height, 1);
    size.value = {
      width: Math.max(100, Math.round(width * scale)),
      height: Math.max(100, Math.round(height * scale)),
    };
  });
  observer.observe(mapElement.value);
});
onUnmounted(() => observer?.disconnect());
const online = ref(!!props.autoLoad),
  offset = ref(0),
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
const view = computed(() =>
  viewport(
    [
      ...(compact.value ? (props.stops ?? []) : []),
      ...(props.origin ? [props.origin] : []),
      ...(props.destination ? [props.destination] : []),
      ...(props.route ?? []),
      ...(props.reference ?? []),
      ...(props.drivers?.length
        ? [...(props.stops ?? []), ...props.drivers.map((d) => d.position)]
        : []),
    ],
    online.value ? offset.value : 0,
    size.value.width,
    size.value.height,
  ),
);
const bounds = computed(() =>
  online.value
    ? JSON.stringify([view.value.center, view.value.zoom, size.value])
    : "",
);
watch(
  bounds,
  async (key, _, onCleanup) => {
    image.value = "";
    loading.value = !!key;
    if (!key) return;
    let active = true,
      url = "";
    onCleanup(() => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    });
    try {
      const blob = await mapPort.static_map(
        view.value.center,
        view.value.zoom,
        props.immersive ? size.value : undefined,
      );
      if (active) {
        url = URL.createObjectURL(blob);
        image.value = url;
      }
    } catch {
      if (active) fallback();
    } finally {
      if (active) loading.value = false;
    }
  },
  { immediate: true },
);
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
  offset.value = 0;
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
  if ((!image.value && !props.drivers) || !props.selecting) return;
  const box = (event.currentTarget as HTMLElement).getBoundingClientRect();
  emit(
    "point",
    view.value.point(
      (size.value.width * (event.clientX - box.left)) / box.width,
      (size.value.height * (event.clientY - box.top)) / box.height,
    ),
  );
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
    p ? { ...view.value.pixel(p), label: i ? "终" : "起" } : null,
  ),
);
const cars = computed(
  () =>
    props.drivers?.map((d) => ({ ...d, ...view.value.pixel(d.position) })) ??
    [],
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
    :class="{ interactive: image && selecting, immersive }"
    @click="pick"
    role="group"
    :aria-label="selecting ? '在地图上选择' + selecting : '行程路线'"
  >
    <img v-if="image" :src="image" alt="高德地图" @error="fallback" />
    <svg :viewBox="`0 0 ${size.width} ${size.height}`" aria-hidden="true">
      <g v-if="!image">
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
        v-if="reference?.length"
        :points="path(reference)"
        fill="none"
        stroke="#485eb0"
        stroke-width="4"
        stroke-dasharray="10 7"
      />
      <g v-if="!compact || immersive">
        <template v-for="(marker, i) in markers" :key="i">
          <g
            v-if="marker"
            :transform="'translate(' + marker.x + ' ' + marker.y + ')'"
          >
            <circle
              r="19"
              :fill="i ? '#a45214' : '#106451'"
              stroke="white"
              stroke-width="3"
            />
            <text
              y="7"
              fill="white"
              font-size="21"
              font-weight="bold"
              text-anchor="middle"
            >
              {{ marker.label }}
            </text>
          </g>
        </template>
      </g>
    </svg>
    <div
      v-for="car in cars"
      :key="car.id"
      class="fleet-car"
      :class="car.state.toLowerCase()"
      :style="{
        left: (car.x / size.width) * 100 + '%',
        top: (car.y / size.height) * 100 + '%',
      }"
      :title="car.name + ' · ' + car.state"
    >
      <svg viewBox="0 0 32 32">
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
        <path d="M11 10h10l-1-4h-8zM11 22h10v3H11z" fill="#dbeafe" />
        <path
          d="M5 10v5m22-5v5"
          stroke="#243c47"
          stroke-width="3"
          stroke-linecap="round"
        />
      </svg>
      <span>{{ car.name }}</span>
    </div>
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
        @click="offset--"
        aria-label="缩小"
      >
        −
      </button>
      <button
        class="link zoom"
        :disabled="loading || view.zoom >= 17"
        @click="offset++"
        aria-label="放大"
      >
        +
      </button>
    </div>
  </div>
  <p v-if="failed && !immersive" role="status">
    高德底图暂不可用，已切回示意图。保留原选点，可重新加载。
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
.immersive .fleet-car {
  margin: 0 !important;
}
.fleet-car {
  position: absolute;
  transform: translate(-50%, -50%);
  color: #263d4b;
  pointer-events: none;
  z-index: 2;
  transition:
    left 2s linear,
    top 2s linear;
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
.map:has(.fleet-car) .fleet-car {
  margin: 18px 12px 0;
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
</style>
