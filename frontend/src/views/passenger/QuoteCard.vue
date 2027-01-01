<script setup lang="ts">
import { computed } from "vue";
import { businessTime, etaDisplay } from "./trip";
import type { Offer } from "./useQuote";
const props = defineProps<{
  offer: Offer;
  expired: boolean;
}>();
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
    <details class="breakdown">
      <summary>费用与路线明细</summary>
      <dl>
        <dt>起步价</dt>
        <dd>¥{{ offer.fare.base }}</dd>
        <dt>里程费</dt>
        <dd>¥{{ offer.fare.distance }}</dd>
        <dt>时长费</dt>
        <dd>¥{{ offer.fare.duration }}</dd>
        <dt>优惠抵扣</dt>
        <dd>−¥{{ offer.fare.discount }}</dd>
        <dt>舍入调整</dt>
        <dd>¥{{ offer.fare.rounding_adjustment }}</dd>
      </dl>
      <div class="references">
        <div>{{ offer.origin.name }} → {{ offer.destination.name }}</div>
        <div>
          {{ (offer.route.distance_m / 1000).toFixed(2) }} 公里 · 约
          {{ duration }}
        </div>

        <div>
          计价规则 {{ offer.pricing_rule_id }} · 报价编号 {{ offer.quote_id }}
        </div>
        <div>
          匹配节点 {{ offer.origin.node_id }} →
          {{ offer.destination.node_id }} ·
          {{ offer.route.source === "AMAP" ? "高德驾车规划" : "Dijkstra" }} ·
          {{ offer.route.network_version }}
        </div>
        <div>{{ eta?.source }} · 北京时间 {{ eta?.updated }} 更新</div>
        <div v-if="offer.historical_basis_version">
          历史依据 {{ offer.historical_basis_version }}
        </div>
      </div>
    </details>
    <div class="fine-print">
      <span v-if="offer.simulated">含教学模拟数据</span>
      <span v-if="expired" class="expired">报价已过期，请重新获取</span>
      <span v-else
        >有效至
        {{ businessTime.format(new Date(offer.expires_at)) }}（北京时间）</span
      >
    </div>
    <slot />
  </section>
</template>
<style scoped>
.fare {
  margin-top: 14px;
  padding: 16px;
  border: 1px solid #dce6e1;
  border-radius: 14px;
  background: #fff;
  color: #233c33;
  overflow-wrap: anywhere;
}
.breakdown {
  font-size: 13px;
}
summary {
  cursor: pointer;
  color: #355b4b;
  font-weight: 500;
  width: fit-content;
  padding-block: 3px;
}
dl {
  margin: 8px 0;
  display: grid;
  grid-template-columns: 1fr auto;
  row-gap: 3px;
}
dd {
  margin: 0;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.references,
.fine-print {
  color: #586b61;
  font-size: 12px;
  line-height: 1.6;
}
.references {
  margin-bottom: 8px;
}
.fine-print {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  margin-top: 5px;
}
.expired {
  color: #974427;
}
</style>
