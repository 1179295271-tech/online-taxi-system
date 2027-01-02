<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue";
import axios from "axios";
import { useRouter } from "vue-router";
import { User, Right } from "@element-plus/icons-vue";
import { useAuth } from "../../stores/auth";
import { homes } from "../../router/access";
import PasswordField from "./PasswordField.vue";
const router = useRouter();
const auth = useAuth();
const keyPrefix = "tongtu.loginWait.";
const lastPhoneKey = keyPrefix + "lastPhone";
const lastPhone = sessionStorage.getItem(lastPhoneKey) || "";
function deadline(key: string) {
  const until = Number(sessionStorage.getItem(keyPrefix + key)) || 0;
  if (until && until <= Date.now()) sessionStorage.removeItem(keyPrefix + key);
  return until;
}
const phone = ref(
  Math.max(deadline(lastPhone), deadline("source")) > Date.now()
    ? lastPhone
    : "",
);
if (!phone.value) sessionStorage.removeItem(lastPhoneKey);
const seconds = ref(0);
let timer: number | undefined;
function syncCountdown() {
  window.clearInterval(timer);
  const until = Math.max(deadline(phone.value), deadline("source"));
  function tick() {
    seconds.value = Math.max(0, Math.ceil((until - Date.now()) / 1000));
    if (!seconds.value) {
      window.clearInterval(timer);
      if (sessionStorage.getItem(lastPhoneKey) === phone.value)
        sessionStorage.removeItem(lastPhoneKey);
    }
  }
  tick();
  if (seconds.value) timer = window.setInterval(tick, 250);
}
watch(phone, syncCountdown, { immediate: true });
onUnmounted(() => window.clearInterval(timer));
const password = ref("");
const busy = ref(false);
const roles = ["乘客", "司机", "管理员"];
function fill(i: number) {
  phone.value = "1990000000" + (i + 1);
  password.value = "RideDemo!26";
}
async function submit() {
  if (busy.value || seconds.value) return;
  const submittedPhone = phone.value;
  busy.value = true;
  try {
    await auth.signIn({ phone: phone.value, password: password.value });
    if (auth.user) await router.replace(homes[auth.user.role]);
  } catch (err) {
    if (axios.isAxiosError(err) && err.response?.status === 429) {
      const detail = err.response.data?.error;
      const wait = Number(detail?.details?.retry_after_s);
      if (
        detail?.code === "LOGIN_RATE_LIMITED" &&
        Number.isFinite(wait) &&
        wait > 0
      ) {
        const key =
          detail.details.scope === "source" ? "source" : submittedPhone;
        const started = Date.now();
        sessionStorage.setItem(keyPrefix + key, String(started + wait * 1000));
        sessionStorage.setItem(lastPhoneKey, submittedPhone);
        syncCountdown();
      }
    }
  } finally {
    busy.value = false;
  }
}
// The local two-window launcher uses the same demo accounts and normal sign-in form.
onMounted(() => {
  if (
    !import.meta.env.DEV ||
    !auth.demo ||
    auth.user ||
    location.hostname !== "127.0.0.1"
  )
    return;
  const role = router.currentRoute.value.query.localDemo;
  if (role === "passenger" || role === "driver") {
    fill(role === "passenger" ? 0 : 1);
    syncCountdown();
    void submit();
  }
});
</script>
<template>
  <div class="login-heading">
    <h2>欢迎回来</h2>
    <p>登录同途出行，开启下一段旅程</p>
  </div>
  <form @submit.prevent="submit">
    <label for="phone">手机号码</label>
    <div class="field">
      <User /><input
        id="phone"
        type="tel"
        required
        autocomplete="username"
        v-model.trim="phone"
        placeholder="请输入 11 位手机号"
        pattern="1[0-9]{10}"
        maxlength="11"
      />
    </div>
    <PasswordField v-model="password" autocomplete="current-password" />
    <button class="primary" type="submit" :disabled="busy || seconds > 0">
      {{
        seconds ? `操作频繁，${seconds} 秒后重试` : busy ? "正在登录…" : "登录"
      }}<Right v-if="!seconds" />
    </button>
    <div v-if="auth.demo" class="quick">
      <div>填入演示账号</div>
      <div class="choices">
        <button
          v-for="(role, i) in roles"
          :key="role"
          type="button"
          @click="fill(i)"
          :aria-pressed="phone === '1990000000' + (i + 1)"
        >
          {{ role }}
        </button>
      </div>
    </div>
  </form>
</template>

<style scoped>
.login-heading {
  margin: 22px 0;
  text-align: center;
}
.login-heading h2 {
  margin: 0;
  font-size: 27px;
  letter-spacing: 1px;
}
.login-heading p {
  margin: 6px 0 0;
  color: #6b7c73;
  font-size: 14px;
}
</style>
