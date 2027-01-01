<script setup lang="ts">
import { onMounted, ref } from "vue";
import type { Types } from "../api/http";
import { savedPlaces, savePlace, deletePlace } from "../api/experience";
const props = defineProps<{
  place?: Types["PlaceDTO"];
  city?: string;
  selectable?: boolean;
}>();
const emit = defineEmits<{ pick: [place: Types["PlaceDTO"], city: string] }>();
const rows = ref<Types["SavedPlaceDTO"][]>([]),
  label = ref("家"),
  busy = ref(false),
  message = ref("");
async function load() {
  try {
    rows.value = await savedPlaces();
  } catch {
    message.value = "常用地址加载失败，可重试";
  }
}
async function save() {
  if (!props.place || !label.value.trim() || busy.value) return;
  busy.value = true;
  message.value = "";
  try {
    await savePlace({
      label: label.value.trim(),
      city: props.city || "当前位置",
      place: { ...props.place, node_id: null },
    });
    await load();
    message.value = "地址已保存至本人账号，同名标签将更新";
  } catch {
    message.value = "地址保存失败，请重试";
  } finally {
    busy.value = false;
  }
}
async function remove(id: string) {
  if (busy.value) return;
  busy.value = true;
  try {
    await deletePlace(id);
    await load();
  } catch {
    message.value = "删除失败，请重试";
  } finally {
    busy.value = false;
  }
}
onMounted(() => void load());
</script>
<template>
  <details class="saved-places">
    <summary>常用地址 · 家 / 公司</summary>
    <p v-if="message" role="status">
      {{ message }} <button @click="load">刷新</button>
    </p>
    <p v-if="!rows.length">暂无常用地址。确认地图或搜索地点后可以保存。</p>
    <div v-for="r in rows" :key="r.id" class="saved-row">
      <button
        :disabled="!selectable || busy"
        @click="emit('pick', r.place, r.city)"
      >
        <b>{{ r.label }}</b
        ><span>{{ r.place.name }}</span
        ><small>{{ r.city }}</small></button
      ><button :disabled="busy" @click="remove(r.id)">删除</button>
    </div>
    <form v-if="place" @submit.prevent="save">
      <input
        v-model="label"
        aria-label="常用地址标签"
        maxlength="32"
        placeholder="家、公司或自定义"
      /><button :disabled="busy || !label.trim()">保存当前地点</button
      ><small>{{ place.name }}</small>
    </form>
  </details>
</template>
<style scoped>
.saved-places {
  margin: 12px 0;
  padding: 12px;
  background: #f8f9f8;
  border-radius: 10px;
  font-size: 12px;
}
.saved-row {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  border-bottom: 1px solid #e8ece8;
  padding: 8px 0;
}
.saved-row > button:first-child {
  flex: 1;
  min-width: 0;
  text-align: left;
}
span,
small {
  display: block;
  overflow-wrap: anywhere;
  color: #718078;
}
form {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 12px;
}
input {
  min-width: 0;
  flex: 1;
}
form small {
  flex-basis: 100%;
}
button {
  color: #236a53;
}
button:disabled {
  color: #64766e;
}
</style>
