<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { RouterLink } from "vue-router";
import { useJourney } from "../composables/useJourney";
import LiveTrip from "./LiveTrip.vue";
const props = defineProps<{ sceneId?: string; orderId: string }>();
const { data, busy, pending, error, percent, load, send } = useJourney(
  () => props.sceneId,
  () => props.orderId,
);
const status = computed(() => data.value?.order.status ?? "ACCEPTED");
const boardingCode = ref("");
watch(
  () => [props.orderId, status.value],
  () => (boardingCode.value = ""),
);
const reached = computed(
  () =>
    !!data.value?.phase &&
    !data.value.moving &&
    data.value.travelled_m >= data.value.total_m,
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
    <RouterLink v-if="!sceneId" to="/driver">返回司机工作台</RouterLink>
    <div class="heading">
      <h2>完整行程 · 分步演示</h2>
      <b>{{ stage }}</b>
    </div>
    <p class="hint">
      ① 下单 → ② 派单/接单 → ③ 接驾 → ④ 上车 → ⑤ 行驶 → ⑥ 送达支付 → ⑦ 评价
    </p>
    <p>
      准备接驾后，本单按模拟位置运行。乘客可在原订单查看进度，行程按测试渠道结算。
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
      <p>
        <strong
          >{{ data.order.origin.name }} →
          {{ data.order.destination.name }}</strong
        ><br /><small>订单号 {{ data.order.order_no }}</small>
      </p>
      <p
        v-if="
          !data.phase &&
          data.order.pickup_note &&
          ['ACCEPTED', 'ARRIVED'].includes(status)
        "
      >
        碰面说明 · {{ data.order.pickup_note }}
      </p>
      <p role="status">{{ data.message }}</p>
      <p v-if="data.phase">
        <b
          >{{ data.phase === "PICKUP" ? "接驾" : "载客" }}进度
          {{ percent.toFixed(0) }}%</b
        >
        · {{ Math.round(data.travelled_m) }} / {{ Math.round(data.total_m) }} 米
        · {{ data.moving ? "行驶中" : "已停靠" }}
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
        <label v-if="status === 'ARRIVED'"
          >乘客上车码
          <input
            v-model="boardingCode"
            inputmode="numeric"
            maxlength="4"
            placeholder="4 位数字"
        /></label>
        <button
          v-if="status === 'ARRIVED'"
          class="primary"
          :disabled="disabled || !/^[0-9]{4}$/.test(boardingCode)"
          @click="send('START', boardingCode)"
        >
          4. 乘客上车，开始行程
        </button>
        <button
          v-if="data.moving"
          class="primary"
          :disabled="disabled"
          @click="send('PAUSE')"
        >
          暂停行驶
        </button>
        <template
          v-if="
            status === 'IN_TRIP' && data.phase === 'SERVICE' && !data.moving
          "
        >
          <p
            v-if="data.travelled_m > 0 && !reached"
            class="stop-note"
            role="status"
          >
            车辆已停靠。现在生成账单，将按已行驶的载客里程和时长结束本单。
          </p>
          <button
            v-if="!reached"
            class="primary"
            :disabled="
              disabled || data.order.billing_status === 'REVIEW_REQUIRED'
            "
            @click="send('MOVE')"
          >
            {{ data.travelled_m > 0 ? "继续行驶" : "开始载客行驶" }}
          </button>
          <button
            v-if="reached || data.travelled_m > 0"
            :class="{ primary: reached }"
            :disabled="
              disabled || data.order.billing_status === 'REVIEW_REQUIRED'
            "
            @click="send('END')"
          >
            生成账单
          </button>
        </template>
      </div>
      <LiveTrip
        v-if="data.phase && ['ACCEPTED', 'ARRIVED', 'IN_TRIP'].includes(status)"
        :order="data.order"
        :scenario-id="sceneId"
        driver
        show-arrival
        @changed="load"
      />
      <p v-if="status === 'WAIT_PAYMENT'">
        已送达：实际模拟费用 ¥{{ data.order.actual_fare }}，{{
          Math.round(data.order.actual_distance_m ?? 0)
        }}米 / {{ Math.round(data.order.actual_duration_s ?? 0) }}秒。
      </p>
      <p v-if="status === 'COMPLETED'">
        订单已完成。进入详情提交评价；订单已产生结算流水，模拟车队可继续接下一单。
      </p>
      <p
        class="next"
        v-if="status === 'WAIT_PAYMENT' || status === 'COMPLETED'"
      >
        司机端履约已完成，请乘客在自己的订单详情测试支付、评价。
      </p>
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
.stop-note {
  flex-basis: 100%;
  margin: 0;
}
.actions .primary {
  width: auto;
  height: auto;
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
