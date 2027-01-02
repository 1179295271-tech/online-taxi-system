<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";
import { post, type Types } from "../../api/http";
import { coords, mapPort } from "../../api/map";
import TripMap from "../../components/TripMap.vue";
import type { MapStop, PlaceDTO, Point } from "../../types/passenger";
import { orderFailure, requestKey } from "./orderCommand";

const props = defineProps<{ order: Types["OrderDTO"] }>();
const emit = defineEmits<{ changed: [] }>();
import { businessTime } from "./trip";
const preview = ref<Types["DestinationPreview"]>();
const open = ref(false),
  busy = ref(false),
  keyword = ref(""),
  message = ref("");
const results = ref<MapStop[]>([]),
  selected = ref<PlaceDTO>();
let sequence = 0;
let pending: { key: string; body: Types["ChangeDestination"] } | undefined;
onUnmounted(() => sequence++);
function reset() {
  sequence++;
  preview.value = undefined;
  results.value = [];
  selected.value = undefined;
  message.value = "";
}
async function search() {
  reset();
  const current = sequence;
  try {
    const hits = await mapPort.search(keyword.value.trim(), "");
    if (current !== sequence) return;
    results.value = hits;
    if (!hits.length) message.value = "没有找到地点，可在地图上点选。";
  } catch {
    if (current === sequence)
      message.value = "地址搜索暂不可用，可在地图上点选。";
  }
}
function select(place: PlaceDTO) {
  reset();
  selected.value = {
    ...coords(place),
    name: place.name,
    node_id: place.node_id ?? null,
  };
}
async function mapPick(point: Point) {
  if (busy.value || pending) return;
  reset();
  const current = sequence;
  const address = await mapPort.reverse_geocode(point).catch(() => undefined);
  if (current === sequence)
    select({
      ...point,
      node_id: null,
      name:
        address?.address?.slice(0, 100) ||
        `地图选点 ${point.longitude.toFixed(5)}, ${point.latitude.toFixed(5)}`,
    });
}
watch(
  () => props.order.version,
  () => {
    sequence++;
    preview.value = undefined;
  },
);
const fareDelta = computed(() =>
  preview.value
    ? Number(preview.value.proposed.fare) - Number(preview.value.current.fare)
    : 0,
);
const minutesDelta = computed(() =>
  preview.value
    ? Math.round(
        (Date.parse(preview.value.proposed.arrives_at) -
          Date.parse(preview.value.current.arrives_at)) /
          60000,
      )
    : 0,
);
async function compare() {
  if (busy.value || !selected.value) return;
  const current = ++sequence;
  busy.value = true;
  message.value = "";
  try {
    const result = await post<Types["DestinationPreview"]>(
      `/orders/${props.order.id}/destination/preview`,
      { expected_version: props.order.version, destination: selected.value },
    );
    if (sequence === current) preview.value = result;
  } catch (e) {
    if (sequence === current)
      message.value =
        orderFailure(e).detail?.message || "暂时无法试算，请重试。";
  } finally {
    busy.value = false;
  }
}
async function submit() {
  if (!selected.value || busy.value || (!preview.value && !pending)) return;
  pending ??= {
    key: requestKey(),
    body: {
      expected_version: props.order.version,
      destination: selected.value,
    },
  };
  busy.value = true;
  try {
    await post<Types["OrderDTO"]>(
      `/orders/${props.order.id}/destination`,
      pending.body,
      pending.key,
    );
    pending = undefined;
    open.value = false;
    reset();
    keyword.value = "";
    message.value = "目的地已修改，司机端将同步新路线。";
    emit("changed");
  } catch (e) {
    const failure = orderFailure(e);
    if (!failure.uncertain || failure.detail?.code === "MAP_UNAVAILABLE")
      pending = undefined;
    message.value = failure.detail?.message || "暂未取得修改结果，请重试。";
    emit("changed");
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="destination-editor">
    <button
      v-if="!open"
      class="link"
      @click="
        reset();
        open = true;
      "
    >
      修改目的地
    </button>
    <template v-else>
      <h3>修改目的地</h3>
      <p>当前目的地 · {{ order.destination.name }}</p>
      <fieldset :disabled="busy || !!pending">
        <form @submit.prevent="search">
          <label
            >新目的地<input
              v-model="keyword"
              placeholder="输入地点名称，或在下方地图选点"
              @input="reset"
          /></label>
          <button :disabled="!keyword.trim()">搜索</button>
        </form>
        <button
          v-for="item in results"
          :key="item.name + item.longitude + item.latitude"
          class="candidate"
          @click="select(item)"
        >
          {{ item.name }} <small>{{ item.address }}</small>
        </button>
        <TripMap
          auto-load
          selecting="终点"
          :origin="order.position ?? order.origin"
          :destination="selected ?? order.destination"
          @point="mapPick"
        />
      </fieldset>
      <p v-if="selected">
        新目的地 · <strong>{{ selected.name }}</strong>
      </p>
      <section v-if="preview" class="comparison" aria-live="polite">
        <div>
          <small>原目的地</small><strong>¥{{ preview.current.fare }}</strong
          >{{ businessTime.format(new Date(preview.current.arrives_at)) }} 到达
        </div>
        <div>
          <small>新目的地</small><strong>¥{{ preview.proposed.fare }}</strong
          >{{ businessTime.format(new Date(preview.proposed.arrives_at)) }} 到达
        </div>
        <p>
          {{
            fareDelta === 0
              ? "预估车费相同"
              : (fareDelta > 0 ? "预计多付 " : "预计少付 ") +
                "¥" +
                Math.abs(fareDelta).toFixed(2)
          }}
          ·
          {{
            minutesDelta === 0
              ? "预计到达时间相近"
              : (minutesDelta > 0 ? "晚到 " : "早到 ") +
                Math.abs(minutesDelta) +
                " 分钟"
          }}
        </p>
      </section>
      <small>车费按本单计价规则和实际行驶里程、时长结算。</small>
      <div class="actions">
        <button
          v-if="!preview && !pending"
          class="primary"
          :disabled="busy || !selected"
          @click="compare"
        >
          {{ busy ? "正在试算…" : "查看车费与时间变化" }}
        </button>
        <button
          v-else
          class="primary"
          :disabled="busy || !selected"
          @click="submit"
        >
          {{ busy ? "正在修改…" : pending ? "重试原请求" : "确认修改" }}
        </button>
        <button
          :disabled="busy || !!pending"
          @click="
            reset();
            open = false;
          "
        >
          保留原目的地
        </button>
      </div>
    </template>
    <p v-if="message" role="status">{{ message }}</p>
  </section>
</template>
<style scoped>
.comparison {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.6rem;
  background: #f2f7f5;
  border-radius: 10px;
  padding: 0.8rem;
  margin: 0.8rem 0;
}
.comparison div {
  display: grid;
  gap: 0.25rem;
}
.comparison p {
  grid-column: 1/-1;
  margin: 0;
}
.destination-editor {
  margin: 1rem 0;
}
fieldset {
  padding: 0;
  margin: 0;
  border: 0;
  min-width: 0;
}
form,
.actions {
  display: flex;
  gap: 0.6rem;
  align-items: end;
  flex-wrap: wrap;
  margin: 0.6rem 0;
}
label {
  flex: 1;
  min-width: 12rem;
}
input,
.candidate {
  display: block;
  width: 100%;
}
.candidate {
  text-align: left;
  margin-bottom: 0.4rem;
}
</style>
