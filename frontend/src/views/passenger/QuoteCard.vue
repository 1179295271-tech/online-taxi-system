<script setup lang="ts">
import { computed } from "vue";
import { businessTime, etaDisplay } from "./trip";
import type { Offer } from "./useQuote";
const props = defineProps<{
  offer: Offer;
  change: string;
  expired: boolean;
  confirmed: boolean;
  pending: boolean;
}>();
defineEmits<{ confirm: [] }>();
const eta = computed(() => etaDisplay(props.offer.service_eta));
const duration = computed(() => {
  const value = props.offer.service_eta.duration_s;
  if (value === null) return "时长未知";
  const seconds = Math.round(value);
  return Math.floor(seconds / 60) + " 分 " + (seconds % 60) + " 秒";
});
</script>
<template>
  <section aria-label="正式报价" class="fare" aria-live="polite">
    <div class="total">
      <span>预计车费</span><b>¥{{ offer.fare.total }}</b>
    </div>
    <div v-if="offer.simulated" class="warning">含教学模拟数据</div>
    <div class="trip">
      {{ offer.origin.name }} → {{ offer.destination.name }}
    </div>
    <div>送达 {{ offer.route.distance_m }} 米 · 约 {{ duration }}</div>
    <div>预计到达 {{ eta?.arrival }}</div>
    <small
      >匹配节点 {{ offer.origin.node_id }} → {{ offer.destination.node_id }} ·
      自主路径 Dijkstra · {{ offer.route.network_version }}</small
    >
    <small>{{ eta?.source }} · 北京时间 {{ eta?.updated }} 更新</small>
    <details>
      <summary>费用明细</summary>
      <div>
        起步 ¥{{ offer.fare.base }} · 里程 ¥{{ offer.fare.distance }} · 时长 ¥{{
          offer.fare.duration
        }}
      </div>
      <div>
        优惠 ¥{{ offer.fare.discount }} · 舍入调整 ¥{{
          offer.fare.rounding_adjustment
        }}
      </div>
      <small
        >计价规则 {{ offer.pricing_rule_id }} · 报价编号
        {{ offer.quote_id }}</small
      >
      <small v-if="offer.historical_basis_version"
        >历史依据 {{ offer.historical_basis_version }}</small
      >
    </details>
    <p v-if="change && !confirmed && !pending" class="warning" role="alert">
      {{ change }}
    </p>
    <p v-if="!pending && expired" class="warning">报价已过期，请重新获取。</p>
    <template v-else-if="!pending">
      <small
        >有效至北京时间
        {{ businessTime.format(new Date(offer.expires_at)) }}</small
      >
      <button v-if="!confirmed" class="primary" @click="$emit('confirm')">
        {{ change ? "确认新报价" : "确认上下车点与报价" }}
      </button>
      <p v-else role="status">已确认本次报价，尚未创建订单。</p>
    </template>
  </section>
</template>
<style scoped>
.fare {
  padding: 14px 16px;
  border-radius: 14px;
  background: #edf7ee;
  margin-top: 16px;
  overflow-wrap: anywhere;
  font-size: 14px;
  color: #1d4b40;
}
.total {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  color: #106451;
}
.total b {
  font-size: 28px;
}
.trip {
  font-weight: 700;
  font-size: 16px;
  margin: 6px 0;
}
small {
  display: block;
  color: #526861;
  font-size: 12px;
  margin-top: 4px;
}
details {
  margin: 10px 0;
  border-block: 1px solid #d8e7dc;
  padding: 7px 0;
  font-size: 13px;
}
summary {
  cursor: pointer;
  font-weight: 600;
}
.warning,
.fare .warning {
  color: #944916;
  font-weight: 600;
}
.primary {
  margin-top: 12px;
}
</style>
