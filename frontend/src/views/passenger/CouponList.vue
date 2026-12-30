<script setup lang="ts">
import type { Types } from "../../api/http";

defineProps<{
  items: Types["AvailablePromotionDTO"][];
  vehicles: { id: string; name: string }[];
  selected: string;
  disabled: boolean;
}>();
defineEmits<{ choose: [id: string] }>();
const time = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});
</script>
<template>
  <details class="wallet">
    <summary>查看可用券与使用说明（{{ items.length }}）</summary>
    <div v-for="item in items" :key="item.promotion_version_id" class="ticket">
      <label>
        <input
          type="radio"
          name="ride-coupon"
          :value="item.promotion_version_id"
          :checked="selected === item.promotion_version_id"
          :disabled="disabled"
          @change="$emit('choose', item.promotion_version_id)"
        />
        <span>{{ item.name }}</span
        ><span class="value">减 ¥{{ item.discount_amount }}</span>
      </label>
      <details class="terms">
        <summary :aria-label="item.name + '使用说明'">使用说明</summary>
        <dl>
          <dt>抵扣条件</dt>
          <dd>
            {{
              Number(item.min_fare)
                ? "车费原价满 ¥" + item.min_fare
                : "无最低车费要求"
            }}，最多抵扣 ¥{{ item.discount_amount }}，实际抵扣不超过车费。
          </dd>
          <dt>订单类型</dt>
          <dd>即时叫车、预约用车</dd>
          <dt>适用车型</dt>
          <dd>
            {{
              item.vehicle_type_id
                ? vehicles.find((v) => v.id === item.vehicle_type_id)?.name ||
                  "车型 " + item.vehicle_type_id
                : "全部可用车型"
            }}
          </dd>
          <dt>有效期</dt>
          <dd>
            北京时间 {{ time.format(new Date(item.valid_from)) }} 起，至
            {{ time.format(new Date(item.valid_until)) }}
            前。预约单按预约出发时间判断。
          </dd>
          <dt>使用次数</dt>
          <dd>
            每人限用 {{ item.per_user_limit }} 次，当前可用
            {{ item.remaining_uses }} 次。
          </dd>
          <dt>叠加规则</dt>
          <dd>每单限用一张，换券后仅按新选的券抵扣。</dd>
          <dt>取消与结算</dt>
          <dd>
            下单时预留名额，行程开始前取消订单可归还。行程结束后按实际车费复核门槛，达到门槛且支付成功后核销。
          </dd>
          <dt>活动编号</dt>
          <dd>{{ item.code }}</dd>
        </dl>
      </details>
    </div>
  </details>
</template>
<style scoped>
.wallet {
  color: #264d3f;
  font-size: 13px;
}
summary {
  cursor: pointer;
  width: fit-content;
  padding: 5px 0;
}
.ticket {
  padding: 10px;
  margin-top: 6px;
  background: white;
  border: 1px solid #d9e5dd;
  border-radius: 9px;
}
.ticket label {
  display: flex;
  gap: 8px;
  align-items: center;
  cursor: pointer;
  min-height: 28px;
  line-height: 1.35;
}
.ticket input {
  margin: 0;
  accent-color: #146650;
}
.value {
  margin-left: auto;
  white-space: nowrap;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.terms {
  margin-left: 21px;
  color: #50665b;
  font-size: 12px;
}
dl {
  margin: 4px 0;
  display: grid;
  grid-template-columns: 5em minmax(0, 1fr);
  line-height: 1.65;
  gap: 6px 10px;
  border-top: 1px solid #e4eae7;
  padding-top: 8px;
}
dt,
dd {
  margin: 0;
  overflow-wrap: anywhere;
}
dd {
  color: #2e483d;
}
</style>
