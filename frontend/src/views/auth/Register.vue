<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { useSmsCode } from "./useSmsCode";
import PasswordField from "./PasswordField.vue";
import { requestSms, registerAccount } from "../../api/auth";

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
} = useSmsCode((body) => requestSms({ ...body, purpose: "REGISTER" }));
const role = ref<"PASSENGER" | "DRIVER">("PASSENGER");
const password = ref("");
const submitting = ref(false);
const router = useRouter();
async function submit() {
  if (!challenge.value || submitting.value || sending.value) return;
  const recipient = phone.value;
  submitting.value = true;
  try {
    await registerAccount({
      phone: phone.value,
      password: password.value,
      role: role.value,
      code: code.value,
      challenge_id: challenge.value,
    });
    ElMessage.success(
      role.value === "DRIVER"
        ? "注册成功，请登录后提交司机资质"
        : "注册成功，请登录",
    );
    await router.replace("/login");
  } catch (err) {
    showPhoneConflict(err, recipient);
  } finally {
    submitting.value = false;
  }
}
</script>
<template>
  <form @submit.prevent="submit">
    <label for="role">账户身份</label>
    <select id="role" v-model="role" class="field">
      <option value="PASSENGER">乘客</option>
      <option value="DRIVER">司机</option>
    </select>
    <label for="phone">手机号码</label>
    <div class="field">
      <input
        id="phone"
        type="tel"
        placeholder="请输入 11 位手机号"
        autocomplete="tel"
        :aria-invalid="!!phoneError"
        :aria-describedby="phoneError ? 'phone-error' : undefined"
        pattern="1[0-9]{10}"
        maxlength="11"
        required
        v-model.trim="phone"
      />
      <button
        type="button"
        :disabled="
          !!phoneError ||
          sending ||
          submitting ||
          seconds > 0 ||
          !/^1[0-9]{10}$/.test(phone)
        "
        @click="send"
      >
        {{
          seconds ? seconds + " 秒后重发" : sending ? "发送中…" : "获取验证码"
        }}
      </button>
    </div>
    <p v-if="phoneError" id="phone-error" role="alert">
      {{ phoneError }} · <RouterLink to="/login">去登录</RouterLink>
    </p>
    <small role="status">{{ hint }}</small>
    <label for="code">短信验证码</label>
    <div class="field">
      <input
        id="code"
        inputmode="numeric"
        placeholder="请输入 6 位验证码"
        autocomplete="one-time-code"
        pattern="[0-9]{6}"
        maxlength="6"
        required
        v-model.trim="code"
      />
    </div>
    <PasswordField v-model="password" autocomplete="new-password" />
    <button
      type="submit"
      class="primary"
      :disabled="submitting || sending || !challenge"
    >
      {{ submitting ? "正在注册…" : "注册" }}
    </button>
  </form>
</template>
<style scoped>
#phone-error {
  margin: 6px 0 0;
  font-size: 14px;
  color: #a13529;
}
#phone-error a {
  color: #106451;
}
</style>
