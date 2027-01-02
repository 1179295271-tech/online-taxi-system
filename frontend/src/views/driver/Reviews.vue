<script setup lang="ts">
import { onScopeDispose, ref, watch } from "vue";
import { Refresh } from "@element-plus/icons-vue";
import { driverRating } from "../../components/driverRating";
import { driverReviews } from "../../api/driver";
import { useAuth } from "../../stores/auth";
import { businessTime } from "../passenger/trip";
import { useQuery } from "../passenger/useQuery";
import { useRoute } from "vue-router";
const route = useRoute();

const auth = useAuth();
const page = ref(1);
const { data, loading, failed, load, reset } = useQuery(() =>
  driverReviews(
    page.value,
    route.query.mode === "SIMULATION" ? "SIMULATION" : "REAL",
  ),
);
function show(target = 1) {
  if (auth.user?.role !== "DRIVER" || loading.value) return;
  page.value = target;
  void load();
}
watch(
  () => [
    auth.user?.role === "DRIVER" ? auth.user.id : undefined,
    route.query.mode,
  ],
  () => {
    reset();
    show();
  },
  { immediate: true, flush: "sync" },
);
onScopeDispose(reset);
const time = (value: string) => businessTime.format(new Date(value));
</script>
<template>
  <div class="row heading">
    <h1>我的评价</h1>
    <button class="link" :disabled="loading" @click="show()">
      <Refresh /> 刷新评价
    </button>
  </div>
  <p>
    {{
      route.query.mode === "SIMULATION"
        ? "模拟场景评价，不计入实际司机评分"
        : "实际业务评价"
    }}
    ·
    <RouterLink
      :to="
        route.query.mode === 'SIMULATION'
          ? '/driver/reviews'
          : '/driver/reviews?mode=SIMULATION'
      "
      >切换实际 / 模拟评价</RouterLink
    >
  </p>
  <p v-if="loading" role="status">正在加载评价…</p>
  <div class="panel" v-else-if="failed" role="alert">
    评价加载失败。<button class="link" @click="show(page)">重新加载</button>
  </div>
  <div v-else-if="data" class="reviews">
    <section class="panel">
      <h2>平均评分</h2>
      <p v-if="!data.total">暂无评分</p>
      <div v-else>
        <strong>{{ driverRating(data.average_score) }}</strong>
      </div>
      <p>共 {{ data.total }} 条评价</p>
      <small v-if="data.rating_updated_at"
        >最近更新 · 北京时间 {{ time(data.rating_updated_at) }}</small
      >
      <details>
        <summary>评分规则</summary>
        每个已完成订单最多计入一次。所有评分等权平均，保留两位小数。提交成功后更新，刷新即可查看。
        <small>规则版本 {{ data.rating_version }}</small>
      </details>
    </section>
    <section class="panel">
      <h2>乘客评价</h2>
      <p v-if="!data.total">暂未收到评价。</p>
      <ul v-else>
        <li v-for="entry in data.items" :key="entry.review_id">
          <div class="row">
            <b
              ><span aria-hidden="true">{{ "★".repeat(entry.score) }}</span>
              匿名乘客 · {{ entry.score.toFixed(1) }} 分</b
            >
            <time :datetime="entry.created_at">{{
              time(entry.created_at)
            }}</time>
          </div>
          <p v-if="entry.content">{{ entry.content }}</p>
          <small v-else>乘客仅打分</small>
        </li>
      </ul>
      <nav class="row" v-if="data.total > data.page_size" aria-label="评价分页">
        <button
          class="link"
          :disabled="data.page <= 1"
          @click="show(data.page - 1)"
        >
          上一页
        </button>
        <small>第 {{ data.page }} 页</small>
        <button
          class="link"
          :disabled="data.page * data.page_size >= data.total"
          @click="show(data.page + 1)"
        >
          下一页
        </button>
      </nav>
    </section>
  </div>
</template>

<style scoped>
.reviews {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 2fr);
  align-items: start;
  gap: 20px;
}
.row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 10px;
}
.heading {
  margin-bottom: 24px;
}
.heading h1 {
  margin: 0;
}
small,
time {
  display: block;
  color: #59706a;
  font-size: 13px;
}
details,
nav {
  margin-top: 16px;
}
summary {
  cursor: pointer;
  font-weight: 600;
  color: #106451;
}
ul {
  padding: 0;
  margin: 0;
  list-style: none;
}
li {
  padding: 14px 0;
  border-bottom: 1px solid #dce8e2;
}
li:last-child {
  padding-bottom: 0;
  border-bottom: none;
}
li span {
  color: #ac6608;
  letter-spacing: 2px;
}
li p {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  color: #162e2b;
  margin-bottom: 0;
}
@media (max-width: 820px) {
  .reviews {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
}
</style>
