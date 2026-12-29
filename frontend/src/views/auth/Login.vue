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
  <main class="login">
    <section class="poster" aria-label="校园出行路线示意">
      <Brand />
      <div class="slogan">
        <p>校园网约车预约管理系统</p>
        <h1>同一座校园，<br />一路好出行。</h1>
      </div>
      <img src="../../assets/campus.svg" alt="校园北门到图书馆的示意路线" />
    </section>
    <section class="entry">
      <form @submit.prevent="submit">
        <Brand class="mobile-brand" />
        <h2>欢迎回来</h2>
        <p>登录你的同途出行账户</p>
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
        <div class="quick">
          <RouterLink to="/register">注册新账户</RouterLink>
        </div>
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
  </main>
</template>
