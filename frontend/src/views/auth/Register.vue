<script setup lang="ts">
import { ref, watch, onUnmounted } from "vue";
import { useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import axios from "axios";
import PasswordField from "./PasswordField.vue";
import { requestSms, registerAccount } from "../../api/auth";

const phone = ref("");
const role = ref<"PASSENGER" | "DRIVER">("PASSENGER");
const password = ref("");
const code = ref("");
const challenge = ref("");
const hint = ref("");
const phoneError = ref("");
const sending = ref(false);
const submitting = ref(false);
const seconds = ref(0);
const router = useRouter();
let timer: ReturnType<typeof setInterval>;
function countdown(duration: number) {
  clearInterval(timer);
  const until = Date.now() + duration * 1000;
  seconds.value = duration;
  timer = setInterval(() => {
    seconds.value = Math.max(0, Math.ceil((until - Date.now()) / 1000));
    if (!seconds.value) clearInterval(timer);
  }, 500);
}
watch(phone, () => {
  phoneError.value = "";
  challenge.value = hint.value = code.value = "";
  clearInterval(timer);
  seconds.value = 0;
});
onUnmounted(() => clearInterval(timer));
function showPhoneConflict(err: unknown, recipient: string) {
  if (
    recipient !== phone.value ||
    !axios.isAxiosError(err) ||
    err.response?.data?.error?.code !== "PHONE_IN_USE"
  )
    return;
  phoneError.value = err.response.data.error.message;
  challenge.value = hint.value = code.value = "";
  clearInterval(timer);
  seconds.value = 0;
}
async function send() {
  if (sending.value || seconds.value || !/^1[0-9]{10}$/.test(phone.value))
    return;
  const recipient = phone.value;
  sending.value = true;
  try {
    const result = await requestSms({
      phone: recipient,
      purpose: "REGISTER",
      request_id: crypto.randomUUID(),
    });
    if (phone.value !== recipient) return;
    challenge.value = result.challenge_id;
    code.value = "";
    hint.value = result.test_code
      ? "开发测试验证码：" + result.test_code
      : "验证码已发送，请查看短信";
    countdown(60);
  } catch (err) {
    showPhoneConflict(err, recipient);
    if (
      phone.value === recipient &&
      axios.isAxiosError(err) &&
      err.response?.status === 429
    )
      countdown(err.response.data.error.details.retry_after_s);
  } finally {
    sending.value = false;
  }
}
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
