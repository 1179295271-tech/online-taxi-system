<script setup lang="ts">
import { ref } from "vue";
import { ElMessage } from "element-plus";
import { requestPhoneChangeSms, updateProfile } from "../../api/auth";
import type { Types } from "../../api/http";
import { useSmsCode } from "./useSmsCode";

const emit = defineEmits<{ saved: [profile: Types["Profile"]]; cancel: [] }>();
const {
  phone,
  code,
  challenge,
  hint,
  phoneError,
  sending,
  seconds,
  send,
  showPhoneConflict,
} = useSmsCode((body) =>
  requestPhoneChangeSms({ ...body, purpose: "CHANGE_PHONE" }),
);
const saving = ref(false);
async function save() {
  if (saving.value || sending.value || !challenge.value) return;
  saving.value = true;
  try {
    const profile = await updateProfile({
      phone_change: {
        phone: phone.value,
        code: code.value,
        challenge_id: challenge.value,
      },
    });
    emit("saved", profile);
    ElMessage.success("手机号已更换，下次请使用新手机号登录");
  } catch (error) {
    showPhoneConflict(error, phone.value);
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <form class="phone-change" @submit.prevent="save">
    <label for="new-phone">新手机号</label>
    <div class="phone-fields">
      <input
        id="new-phone"
        v-model.trim="phone"
        type="tel"
        pattern="1[0-9]{10}"
        maxlength="11"
        required
        placeholder="请输入 11 位手机号"
        autocomplete="tel"
        :disabled="saving"
      />
      <button
        type="button"
        :disabled="
          saving ||
          sending ||
          seconds > 0 ||
          !!phoneError ||
          !/^1[0-9]{10}$/.test(phone)
        "
        @click="send"
      >
        {{
          seconds ? seconds + " 秒后重发" : sending ? "发送中…" : "获取验证码"
        }}
      </button>
    </div>
    <small v-if="phoneError" role="alert">{{ phoneError }}</small>
    <small v-else-if="hint" role="status">{{ hint }}</small>
    <label for="change-code">短信验证码</label>
    <input
      id="change-code"
      v-model.trim="code"
      inputmode="numeric"
      autocomplete="one-time-code"
      required
      pattern="[0-9]{6}"
      maxlength="6"
      placeholder="请输入 6 位验证码"
      :disabled="saving"
    />
    <div class="buttons">
      <button
        class="confirm"
        :disabled="saving || sending || !challenge || code.length !== 6"
      >
        确认更换
      </button>
      <button type="button" :disabled="saving" @click="emit('cancel')">
        取消
      </button>
    </div>
  </form>
</template>
<style scoped>
.phone-change {
  display: grid;
  gap: 8px;
  margin: 0 0 16px;
  padding: 18px clamp(16px, 4vw, 28px);
  background: #f7faf8;
}
.phone-fields,
.buttons {
  display: flex;
  align-items: center;
  gap: 12px;
}
input {
  width: 100%;
  min-width: 0;
  max-width: 24rem;
  box-sizing: border-box;
  border: 1px solid #bdcfc6;
  border-radius: 8px;
  padding: 9px 12px;
  font: inherit;
}
button {
  color: #106451;
  white-space: nowrap;
}
button:disabled {
  opacity: 0.55;
}
.confirm {
  background: #106451;
  color: white;
  padding: 8px 14px;
  border-radius: 8px;
}
small[role="alert"] {
  color: #a13529;
}
.buttons {
  margin-top: 6px;
}
</style>
