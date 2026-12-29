<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { User, Lock, Right, View, Hide } from "@element-plus/icons-vue";
import { useAuth } from "../../stores/auth";
import { homes } from "../../router/access";
import Brand from "../../components/Brand.vue";
const router = useRouter();
const auth = useAuth();
const phone = ref("");
const password = ref("");
const reveal = ref(false);
const busy = ref(false);
const roles = ["乘客", "司机", "管理员"];
function fill(i: number) {
  phone.value = "1990000000" + (i + 1);
  password.value = "RideDemo!26";
}
async function submit() {
  if (busy.value) return;
  busy.value = true;
  try {
    await auth.signIn({ phone: phone.value, password: password.value });
    if (auth.user) await router.replace(homes[auth.user.role]);
  } catch {
    /* The shared interceptor displays request errors. */
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <main class="login-page">
    <section class="login-card" aria-labelledby="login-title">
      <div class="login-brand">
        <Brand />
        <p>校园网约车预约管理系统</p>
      </div>
      <div class="login-heading">
        <h1 id="login-title">欢迎回来</h1>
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
        <label for="password">密码</label>
        <div class="field">
          <Lock /><input
            id="password"
            :type="reveal ? 'text' : 'password'"
            required
            maxlength="128"
            autocomplete="current-password"
            v-model="password"
            placeholder="请输入密码"
          /><button
            type="button"
            :aria-label="reveal ? '隐藏密码' : '显示密码'"
            @click="reveal = !reveal"
          >
            <Hide v-if="reveal" /><View v-else />
          </button>
        </div>
        <button class="primary" type="submit" :disabled="busy">
          {{ busy ? "正在登录…" : "登录" }}<Right />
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
    </section>
    <p class="login-footer">同一座校园，一路好出行。</p>
  </main>
</template>

<style scoped>
.login-page {
  min-height: 100dvh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
  background:
    radial-gradient(ellipse at 12% 12%, #dceee1 0%, transparent 48%),
    radial-gradient(ellipse at 90% 90%, #e7efd8 0%, transparent 45%), #f3f7f4;
}
.login-card {
  width: 100%;
  max-width: 440px;
  padding: 36px 36px 32px;
  border: 1px solid #e1e9e2;
  border-radius: 24px;
  background: #fff;
  box-shadow:
    0 20px 70px #194e3510,
    0 2px 8px #194e3504;
}
.login-brand {
  padding-bottom: 24px;
  border-bottom: 1px solid #edf1ee;
  text-align: center;
}
.login-brand :deep(.brand) {
  justify-content: center;
}
.login-brand p {
  margin: 10px 0 0;
  color: #60766b;
  font-size: 12px;
  letter-spacing: 1.5px;
}
.login-heading {
  margin: 24px 0;
  text-align: center;
}
.login-heading h1 {
  margin: 0;
  font-size: 27px;
  font-weight: 700;
  letter-spacing: 1px;
}
.login-heading p {
  margin: 6px 0 0;
  color: #6b7c73;
  font-size: 14px;
}
label {
  display: block;
  margin: 18px 0 8px;
  font-size: 14px;
  font-weight: 600;
}
.field {
  background: #fcfdfc;
}
.field button {
  display: grid;
  place-items: center;
  min-width: 32px;
  min-height: 40px;
}
.primary {
  margin-top: 24px;
  box-shadow: 0 4px 12px #10645114;
}
.quick {
  margin-top: 26px;
  color: #6b7c73;
  font-size: 12px;
  text-align: center;
}
.quick > div:first-child {
  display: flex;
  align-items: center;
  gap: 14px;
}
.quick > div:first-child::before,
.quick > div:first-child::after {
  content: "";
  flex: 1;
  height: 1px;
  background: #e8ede9;
}
.choices {
  display: flex;
  gap: 10px;
  margin-top: 16px;
}
.choices button {
  flex: 1;
  min-height: 44px;
  padding: 8px;
  border: 1px solid #e4ebe6;
  border-radius: 10px;
  background: #f6f9f6;
  color: #436455;
  font-size: 14px;
}
.choices button[aria-pressed="true"] {
  border-color: #8ab5a7;
  background: #e7f3eb;
  color: #105849;
}
button:focus-visible {
  outline: 3px solid #8ab5a7;
  outline-offset: 3px;
}
.login-footer {
  margin: 22px 0 0;
  color: #738478;
  font-size: 12px;
  letter-spacing: 2px;
}
@media (max-width: 480px) {
  .login-page {
    padding: 24px 18px;
  }
  .login-card {
    padding: 28px 24px;
    border-radius: 20px;
  }
}
@media (max-height: 700px) {
  .login-page {
    padding-top: 20px;
    padding-bottom: 20px;
  }
  .login-card {
    padding-top: 24px;
    padding-bottom: 24px;
  }
  .login-brand {
    padding-bottom: 16px;
  }
  .login-heading {
    margin: 16px 0;
  }
  .quick {
    margin-top: 16px;
  }
  .login-footer {
    margin-top: 14px;
  }
}
</style>
