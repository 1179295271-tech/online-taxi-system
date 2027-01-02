<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { cities } from "../../api/city";
import { listMapCities } from "../../api/map";
import { useQuery } from "./useQuery";
import { matchCities, type RideCity } from "./citySearch";

const emit = defineEmits<{ select: [city: RideCity]; close: [] }>();
const input = ref("");
const catalog = useQuery(listMapCities);
onMounted(catalog.load);
const matches = computed<RideCity[]>(() =>
  input.value.trim()
    ? matchCities(catalog.data.value ?? cities, input.value)
    : cities,
);
function submit() {
  if (input.value.trim() && matches.value.length === 1)
    emit("select", matches.value[0]);
}
</script>

<template>
  <section
    class="city-dialog"
    role="dialog"
    aria-label="选择出发城市"
    @keydown.esc="emit('close')"
  >
    <h3>选择出发城市</h3>
    <form @submit.prevent="submit">
      <input
        v-model="input"
        type="search"
        maxlength="40"
        placeholder="输入省份或城市，如河北、成都"
        aria-label="搜索省份或城市"
      />
    </form>
    <p class="place-note" role="status">
      {{
        input.trim()
          ? matches.length
            ? "请选择出发城市"
            : catalog.loading.value
              ? "正在加载全国城市…"
              : catalog.failed.value
                ? "暂时只能搜索常用城市"
                : "未找到匹配城市，请更换省份或城市名称。"
          : "常用城市"
      }}
    </p>
    <div v-if="matches.length" class="city-options">
      <button
        v-for="city in matches"
        :key="(city.province ?? '') + city.name"
        @click="emit('select', city)"
      >
        {{ city.name
        }}<small v-if="city.province && city.province !== city.name">{{
          city.province
        }}</small>
      </button>
    </div>
    <button
      v-if="catalog.failed.value"
      class="text-muted"
      @click="catalog.load"
    >
      重新加载全国城市
    </button>
    <button class="text-muted" @click="emit('close')">关闭</button>
  </section>
</template>
