<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from "vue";
import { couponCenter, dailyCoupon } from "../../api/coupons";
import type { Types } from "../../api/http";

const data = ref<Types["CouponCenter"]>();
const busy = ref(false);
const loading = ref(false);
const error = ref("");
const notice = ref("");
const expanded = ref(false);
const expiry = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
let revision = 0;
let refreshTimer: number;
async function refresh() {
  const current = ++revision;
  loading.value = true;
  try {
    const result = await couponCenter();
    if (current === revision) {
      data.value = result;
      error.value = "";
    }
  } catch {
    if (current === revision) error.value = "券包暂时无法加载";
  } finally {
    if (current === revision) loading.value = false;
  }
}
async function claim() {
  if (busy.value || data.value?.claimed_today) return;
  busy.value = true;
  error.value = "";
  try {
    const ticket = await dailyCoupon();
    if (data.value) data.value.claimed_today = true;
    notice.value =
      "已领取" + Number(ticket.discount_amount) + "元" + ticket.name;
    expanded.value = true;
    await refresh();
  } catch {
    error.value = "领取结果待确认，请刷新券包后重试";
  } finally {
    busy.value = false;
  }
}
function toggleWallet() {
  expanded.value = !expanded.value;
  if (expanded.value) void refresh();
}
onMounted(() => {
  void refresh();
  window.addEventListener("focus", refresh);
  refreshTimer = window.setInterval(() => {
    if (!document.hidden && !busy.value && !loading.value) void refresh();
  }, 60_000);
});
onBeforeUnmount(() => {
  revision++;
  window.clearInterval(refreshTimer);
  window.removeEventListener("focus", refresh);
});
</script>
<template>
  <section class="coupon-center" aria-label="出行领券">
    <header>
      <h2>出行<span>领券</span></h2>
      <button
        class="wallet-link"
        :aria-expanded="expanded"
        @click="toggleWallet"
      >
        我的券包<span v-if="data"> · {{ data.coupons.length }}</span>
        {{ expanded ? "⌃" : "›" }}
      </button>
    </header>
    <div v-if="data" class="offers">
      <div v-for="item in data.offers" :key="item.name" class="offer">
        <span class="ticket-name">{{ item.name }}</span>
        <strong><small>¥</small>{{ Number(item.discount_amount) }}</strong>
        <span>{{
          Number(item.min_fare)
            ? "满" + Number(item.min_fare) + "元可用"
            : "无门槛"
        }}</span>
      </div>
    </div>
    <div v-if="data" class="claim-row">
      <span>每日随机一张<span class="separator"> · </span>领后3天有效</span
      ><button
        class="claim"
        :disabled="busy || data.claimed_today"
        @click="claim"
      >
        {{ busy ? "领取中…" : data.claimed_today ? "今日已领" : "随机领一张" }}
      </button>
    </div>
    <p role="status" v-if="!data && loading">正在加载优惠券…</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="error" role="alert">
      {{ error }} <button class="wallet-link" @click="refresh">重新加载</button>
    </p>
    <div v-if="expanded && data" class="my-wallet">
      <p v-if="!data.coupons.length">暂无可用券</p>
      <div
        v-for="ticket in data.coupons"
        :key="ticket.promotion_version_id"
        class="owned"
      >
        <strong>¥{{ Number(ticket.discount_amount) }}</strong>
        <div>
          <b>{{ ticket.name }}</b
          ><small
            >{{
              Number(ticket.min_fare)
                ? "满" + Number(ticket.min_fare) + "元可用"
                : "无门槛"
            }}
            · {{ ticket.source === "ADMIN" ? "管理员发放" : "每日领取" }}</small
          ><small
            >至
            {{ expiry.format(new Date(ticket.valid_until)) }}（北京时间）</small
          >
        </div>
      </div>
      <p v-if="data.coupons.length">
        每单限用一张，报价时默认选用抵扣最多的可用券。
      </p>
    </div>
  </section>
</template>
<style scoped>
.coupon-center {
  position: relative;
  z-index: 1;
  box-sizing: border-box;
  border-radius: 22px;
  background: white;
  padding: 20px clamp(14px, 2vw, 24px);
  color: #262b2a;
  box-shadow: 0 8px 30px #20354c0c;
}
header,
.claim-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
h2 {
  margin: 0;
  font-size: 20px;
  letter-spacing: 0.02em;
}
h2 span {
  color: #c65322;
}
.wallet-link {
  border: 0;
  background: none;
  color: #83513b;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
  padding: 5px 2px;
}
.offers {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 7px;
  margin: 14px 0;
}
.offer {
  border-radius: 12px;
  padding: 10px 4px;
  text-align: center;
  background: linear-gradient(155deg, #fff7ee, #ffebdf);
  color: #834c31;
  display: grid;
  gap: 3px;
  font-size: 12px;
  overflow-wrap: anywhere;
}
.offer strong {
  font: 600 clamp(22px, 2vw, 28px) / 1.15 system-ui;
  color: #bd4818;
}
.offer strong small {
  font-size: 12px;
  margin-right: 2px;
}
.ticket-name {
  font-weight: 600;
}
.claim-row {
  font-size: 12px;
  color: #705d52;
}
.claim {
  border: 0;
  background: #bd4b1c;
  color: white;
  border-radius: 20px;
  font-weight: 600;
  padding: 8px 14px;
  cursor: pointer;
}
.claim:disabled {
  background: #f2e9e2;
  color: #725d50;
  cursor: default;
}
.my-wallet {
  border-top: 1px solid #eee4db;
  margin-top: 12px;
  max-height: 230px;
  overflow-y: auto;
}
.owned {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 9px 0;
  border-bottom: 1px solid #f1ebe7;
}
.owned strong {
  color: #b5481c;
  min-width: 3em;
}
.owned b,
.owned small {
  display: block;
}
.owned small,
p {
  font-size: 12px;
  color: #655e58;
  margin: 3px 0;
  line-height: 1.5;
}
@media (max-width: 760px) {
  .coupon-center {
    margin: 12px 12px 22px;
  }
}
</style>
