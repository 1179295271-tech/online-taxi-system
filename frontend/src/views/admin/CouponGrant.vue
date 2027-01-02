<script setup lang="ts">
import { ref } from "vue";
import { issueCoupon } from "../../api/coupons";
const phone = ref(""),
  discount = ref("5.00"),
  minimum = ref("0.00"),
  busy = ref(false),
  result = ref("");
let lastPayload = "",
  key = "";
async function grant() {
  if (busy.value) return;
  const body = {
    phone: phone.value.trim(),
    discount_amount: Number(discount.value).toFixed(2),
    min_fare: Number(minimum.value).toFixed(2),
  };
  const payload = JSON.stringify(body);
  if (lastPayload !== payload || !key) {
    key = crypto.randomUUID();
    lastPayload = payload;
  }
  result.value = "";
  busy.value = true;
  try {
    const coupon = await issueCoupon(body, key);
    result.value =
      "已向尾号 " +
      body.phone.slice(-4) +
      " 的乘客发放 " +
      Number(coupon.discount_amount) +
      " 元券";
    phone.value = "";
    key = "";
  } catch {
    result.value = "发放未确认，请核对乘客手机号后重试。";
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="panel">
    <h2>乘客发券</h2>
    <form class="grant-form" @submit.prevent="grant">
      <label
        >乘客手机号<input
          v-model="phone"
          type="tel"
          required
          pattern="1[3-9][0-9]{9}"
          maxlength="11"
          placeholder="输入已注册的乘客手机号"
      /></label>
      <label
        >抵扣金额（元）<input
          v-model="discount"
          type="number"
          min="0.01"
          max="99999999.99"
          step="0.01"
          required
      /></label>
      <label
        >最低车费（元）<input
          v-model="minimum"
          type="number"
          min="0"
          max="99999999.99"
          step="0.01"
          required
      /></label>
      <button type="submit" :disabled="busy">
        {{ busy ? "发放中…" : "发放优惠券" }}
      </button>
    </form>
    <p>发放后直接进入乘客券包，3天内有效，每单限用一张。</p>
    <p v-if="result" role="status">{{ result }}</p>
  </section>
</template>
<style scoped>
.grant-form {
  display: flex;
  align-items: end;
  gap: 12px;
  flex-wrap: wrap;
}
.grant-form label {
  display: grid;
  gap: 5px;
  font-size: 13px;
}
.grant-form input {
  border: 1px solid #cad5ce;
  border-radius: 8px;
  padding: 8px 10px;
  width: 13em;
}
.grant-form button {
  border: 0;
  border-radius: 8px;
  padding: 9px 16px;
  background: #205d48;
  color: white;
  cursor: pointer;
}
</style>
