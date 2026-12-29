<script setup lang="ts">
import { computed, ref } from "vue";
import { Aim } from "@element-plus/icons-vue";
import type { Types } from "../api/http";
import { locate, locationError } from "./location";

type Stop = Types["Place"];
const origin = defineModel<Stop>("origin", { required: true });
const destination = defineModel<Stop>("destination", { required: true });
const points: Record<Stop, [number, number]> = {
  北门: [108, 88],
  图书馆: [462, 192],
  体育馆: [162, 260],
};
const selecting = ref<"起点" | "终点">("起点");
const hint = ref("");
const locating = ref(false);

const path = computed(() => {
  const [x, y] = points[origin.value];
  const [endX, endY] = points[destination.value];
  if (origin.value === destination.value) return "";
  // 示意图沿校园中路连线，不参与计价和导航。
  return `M${x} ${y} H300 V${endY} H${endX}`;
});
async function requestLocation() {
  locating.value = true;
  hint.value = "正在获取位置…";
  try {
    const position = await locate();
    hint.value = `定位精度约 ${Math.round(position.accuracy_m)} 米。示意图不匹配真实坐标，请手动选点。`;
  } catch (error) {
    hint.value = locationError(error);
  } finally {
    locating.value = false;
  }
}
function select(stop: Stop) {
  if (selecting.value === "起点") {
    origin.value = stop;
    selecting.value = "终点";
  } else destination.value = stop;
}
</script>
<template>
  <section class="panel trip-map" aria-label="模拟校园地图">
    <div class="tools">
      <h2>校园选点</h2>
      <button class="link" :disabled="locating" @click="requestLocation">
        <Aim /> 获取定位
      </button>
    </div>
    <p v-if="hint" role="status">{{ hint }}</p>
    <div class="map" role="group" :aria-label="'在示意图上选择' + selecting">
      <svg viewBox="0 0 600 320" preserveAspectRatio="none" aria-hidden="true">
        <defs>
          <pattern
            id="campus-blocks"
            width="152"
            height="103"
            patternUnits="userSpaceOnUse"
          >
            <rect x="5" y="5" width="142" height="93" rx="10" fill="#e0eddf" />
            <path
              d="M23 29h61m24 0h20M24 51v21h48m25-21v21h29"
              fill="none"
              stroke="#c0dccd"
              stroke-width="15"
              stroke-linejoin="round"
            />
          </pattern>
        </defs>
        <rect width="600" height="320" fill="url(#campus-blocks)" />
        <path
          d="M-12 178Q144 188 212 138T435 126T623 44"
          fill="none"
          stroke="#a8dcd9"
          stroke-width="32"
        />
        <rect x="332" y="212" width="121" height="105" rx="22" fill="#bbdfa9" />
        <rect
          x="356"
          y="232"
          width="72"
          height="62"
          rx="26"
          fill="none"
          stroke="#f3f7d9"
          stroke-width="7"
        />
        <g fill="none" stroke-linejoin="round">
          <path
            d="M0 88H600M0 260H300M300 192H600M108 0V320M300 0V320M462 0V320"
            stroke="#fffef7"
            stroke-width="20"
          />
          <path
            :d="path"
            stroke="#13735c"
            stroke-width="7"
            stroke-linecap="round"
          />
        </g>
      </svg>
      <button
        v-for="([x, y], name) in points"
        :key="name"
        class="pin"
        :class="{
          start: name === origin,
          end: name === destination && name !== origin,
        }"
        :aria-label="'选为' + selecting + '：' + name"
        :style="{ left: x / 6 + '%', top: y / 3.2 + '%' }"
        @click="select(name)"
      >
        <span
          >{{ name === origin ? "起 · " : name === destination ? "终 · " : ""
          }}{{ name }}</span
        >
      </button>
    </div>
    <div class="tools">
      <span>点选{{ selecting }} · 模拟路线</span>
      <div class="target" role="group" aria-label="选择起点或终点">
        <button
          :aria-pressed="selecting === '起点'"
          @click="selecting = '起点'"
        >
          起点
        </button>
        <button
          :aria-pressed="selecting === '终点'"
          @click="selecting = '终点'"
        >
          终点
        </button>
      </div>
    </div>
  </section>
</template>
<style scoped>
.trip-map {
  min-width: 0;
}
.tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  color: #536a64;
  font-size: 13px;
}
.tools h2 {
  color: #162e2b;
}
.map {
  position: relative;
  background: #f8faf2;
  border-radius: 13px;
  overflow: hidden;
  margin: 16px 0 10px;
  width: 100%;
  aspect-ratio: 1.85;
  min-height: 200px;
}
.map svg {
  width: 100%;
  height: 100%;
  display: block;
}
.pin {
  position: absolute;
  transform: translate(-50%, -100%);
  padding: 0 0 11px;
  white-space: nowrap;
  font-weight: 600;
  font-size: 13px;
}
.pin span {
  display: block;
  background: white;
  color: #15453d;
  padding: 5px 10px;
  border-radius: 9px;
  box-shadow: 0 2px 7px #15362920;
}
.pin:after {
  content: "";
  position: absolute;
  bottom: -6px;
  left: calc(50% - 7px);
  width: 8px;
  height: 8px;
  border-radius: 50%;
  border: 3px solid white;
  background: #487367;
  box-shadow: 0 1px 4px #163b3255;
}
.start span,
.start:after,
.target button[aria-pressed="true"] {
  background: #106451;
  color: white;
}
.end span,
.end:after {
  background: #fbd076;
  color: #583300;
}
.target {
  background: #f0f5f2;
  border-radius: 10px;
  padding: 3px;
}
.target button {
  border-radius: 8px;
  min-height: 36px;
  padding: 0 13px;
}
</style>
