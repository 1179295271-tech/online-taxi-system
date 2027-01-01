<script setup lang="ts">
import { computed } from "vue";
import type { Types } from "../api/http";
import { useJourney } from "../composables/useJourney";
import TripMap from "./TripMap.vue";
const props = defineProps<{ sceneId: string; order: Types["OrderDTO"] }>();
const { data, busy, pending, error, percent, load, send } = useJourney(
  () => props.sceneId,
  () => props.order.id,
);
const status = computed(() => data.value?.order.status ?? props.order.status);
const reached = computed(
  () => !!data.value?.phase && !data.value.moving && percent.value >= 99.999,
);
const disabled = computed(() => busy.value || !!pending.value || !data.value);
const stage = computed(
  () =>
    ({
      ACCEPTED: "③ 接驾",
      ARRIVED: "④ 上车确认",
      IN_TRIP: "⑤ 载客行驶",
      WAIT_PAYMENT: "⑥ 送达与支付",
      COMPLETED: "⑦ 评价与结算",
      CANCELLED: "已取消",
    })[status.value as "ACCEPTED"] || status.value,
);
</script>
<template>
  <section class="journey-control card" aria-label="完整行程分步演示">
    <div class="heading">
      <h2>完整行程 · 分步演示</h2>
      <b>{{ stage }}</b>
    </div>
    <p class="hint">
      ① 下单 → ② 派单/接单 → ③ 接驾 → ④ 上车 → ⑤ 行驶 → ⑥ 送达支付 → ⑦ 评价
    </p>
    <p>
      仅控制本场景模拟司机，按真实经过时间模拟，暂停时继续记录停车位置。演示速度约43km/h，推荐200～500米短路线。
    </p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <button :disabled="busy" @click="load">刷新分步状态</button>
    <button
      v-if="pending"
      :disabled="busy"
      class="primary"
      @click="send(pending.body.action)"
    >
      核实并重试原步骤
    </button>
    <template v-if="data">
      <p role="status">{{ data.message }}</p>
      <p v-if="data.phase">
        <b
          >{{ data.phase === "PICKUP" ? "接驾" : "载客" }}进度
          {{ percent.toFixed(0) }}%</b
        >
        · {{ Math.round(data.travelled_m) }} / {{ Math.round(data.total_m) }} 米
        · {{ data.moving ? "行驶中" : "停车讲解" }}
      </p>
      <progress
        v-if="data.phase"
        :value="percent"
        max="100"
        aria-label="本段行驶进度"
      />
      <small v-if="data.updated_at"
        >采样于
        {{
          new Date(data.updated_at).toLocaleTimeString("zh-CN")
        }}；后台每约2秒采样。载客停车讲解的时间也计入模拟账单。</small
      >
      <div class="actions">
        <button
          v-if="status === 'ACCEPTED' && !data.phase"
          class="primary"
          :disabled="disabled"
          @click="send('PREPARE')"
        >
          1. 准备接驾路线
        </button>
        <button
          v-if="status === 'ACCEPTED' && data.phase === 'PICKUP' && !reached"
          class="primary"
          :disabled="disabled || data.moving"
          @click="send('MOVE')"
        >
          2. 前往上车点
        </button>
        <button
          v-if="status === 'ACCEPTED'"
          :disabled="disabled || !reached"
          @click="send('ARRIVE')"
        >
          3. 确认司机到达
        </button>
        <button
          v-if="status === 'ARRIVED'"
          class="primary"
          :disabled="disabled"
          @click="send('START')"
        >
          4. 乘客上车，开始行程
        </button>
        <button
          v-if="status === 'IN_TRIP' && !reached"
          class="primary"
          :disabled="
            disabled ||
            data.moving ||
            data.order.billing_status === 'REVIEW_REQUIRED'
          "
          @click="send('MOVE')"
        >
          5. 行驶下一段（25%路程）
        </button>
        <button v-if="data.moving" :disabled="disabled" @click="send('PAUSE')">
          暂停行驶，停车讲解
        </button>
        <button
          v-if="status === 'IN_TRIP'"
          class="primary"
          :disabled="
            disabled ||
            !reached ||
            data.order.billing_status === 'REVIEW_REQUIRED'
          "
          @click="send('END')"
        >
          6. 确认送达，结束并生成账单
        </button>
      </div>
      <TripMap
        v-if="data.route && ['ACCEPTED', 'ARRIVED', 'IN_TRIP'].includes(status)"
        auto-load
        :camera-key="`${order.id}:${data.phase}`"
        :origin="data.route.polyline[0]"
        :destination="data.route.polyline.at(-1)"
        :route="data.route.polyline"
        :position="data.order.position ?? undefined"
        :position-stale="
          !data.updated_at || Date.now() - Date.parse(data.updated_at) > 15000
        "
      />
      <p v-if="status === 'WAIT_PAYMENT'">
        已送达：实际模拟费用 ¥{{ data.order.actual_fare }}，{{
          Math.round(data.order.actual_distance_m ?? 0)
        }}米 / {{ Math.round(data.order.actual_duration_s ?? 0) }}秒。
      </p>
      <p v-if="status === 'COMPLETED'">
        订单已完成。进入详情提交评价；订单已产生结算流水，模拟车队可继续接下一单。
      </p>
      <RouterLink class="next" :to="'/passenger/orders/' + order.id">{{
        status === "WAIT_PAYMENT"
          ? "去订单详情测试支付 →"
          : status === "COMPLETED"
            ? "查看账单 / 提交评价 →"
            : "打开乘客行程详情 →"
      }}</RouterLink>
    </template>
  </section>
</template>
<style scoped>
.journey-control {
  margin: 18px 0;
  padding: 20px;
  border: 1px solid #c9dfd3;
  border-radius: 16px;
  background: #fff;
}
.heading,
.actions {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}
.heading {
  justify-content: space-between;
}
h2 {
  margin: 0;
}
p {
  line-height: 1.7;
  font-size: 13px;
}
.hint,
small {
  color: #637a6f;
}
small {
  display: block;
  margin: 8px 0;
  line-height: 1.7;
}
progress {
  width: 100%;
  accent-color: #176e57;
  height: 16px;
}
.actions {
  margin: 14px 0;
}
button {
  border-radius: 9px;
  padding: 10px 14px;
  background: #eef5f0;
  color: #176e57;
  margin: 4px 8px 4px 0;
}
button.primary {
  background: #176e57;
  color: white;
}
button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.next {
  display: inline-block;
  margin-top: 16px;
  color: #176e57;
  font-weight: 600;
}
.error {
  color: #a43b20;
}
</style>
