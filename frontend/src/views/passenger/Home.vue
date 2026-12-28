<script setup lang="ts">
import { ref, onMounted } from "vue";
import { Switch } from "@element-plus/icons-vue";
import type { Types } from "../../api/http";
import { preview } from "../../api/intelligent";
import { useAuth } from "../../stores/auth";
import { contacts } from "../../api/passenger";
const auth = useAuth();
const places: Types["Place"][] = ["北门", "图书馆", "体育馆"];
const origin = ref(places[0]),
  destination = ref(places[1]);
const result = ref<Types["Preview"]>();
const list = ref<Types["Contact"][]>([]);
const loading = ref(false);
async function query() {
  loading.value = true;
  try {
    result.value = await preview(origin.value, destination.value);
  } catch {
    result.value = undefined;
  } finally {
    loading.value = false;
  }
}
function swap() {
  [origin.value, destination.value] = [destination.value, origin.value];
}
onMounted(async () => {
  try {
    list.value = await contacts();
  } catch {
    /* shown by interceptor */
  }
});
</script>
<template>
  <h1>你好，{{ auth.user?.display_name }}</h1>
  <div class="columns">
    <section v-if="auth.demo" class="panel">
      <h2>路线预览</h2>
      <p>使用模拟地点和报价，仅供联调。</p>
      <div class="stops">
        <select
          aria-label="起点"
          v-model="origin"
          @change="result = undefined"
          :disabled="loading"
        >
          <option v-for="p in places" :key="p">{{ p }}</option>
        </select>
        <button class="link" aria-label="交换地点" @click="swap">
          <Switch />
        </button>
        <select
          aria-label="终点"
          v-model="destination"
          @change="result = undefined"
          :disabled="loading"
        >
          <option v-for="p in places" :key="p">{{ p }}</option>
        </select>
      </div>
      <button
        class="primary"
        :disabled="loading || origin === destination"
        @click="query"
      >
        {{ origin === destination ? "请选择不同的地点" : "查看预估" }}
      </button>
      <p v-if="result" class="estimate">
        {{ result.distance_m / 1000 }} 公里　{{
          result.duration_s / 60
        }}
        分钟　¥{{ result.estimated_fare }}
      </p>
    </section>
    <section class="panel">
      <h2>紧急联系人</h2>
      <p v-for="c in list" :key="c.id">{{ c.name }}　{{ c.phone }}</p>
      <p v-if="!list.length">暂无联系人</p>
    </section>
  </div>
</template>
