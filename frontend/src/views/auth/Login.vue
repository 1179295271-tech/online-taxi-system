<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { User, Right } from "@element-plus/icons-vue";
import { useAuth } from "../../stores/auth";
import { homes } from "../../router/access";
import PasswordField from "./PasswordField.vue";
const router = useRouter();
const auth = useAuth();
const phone = ref("");
const password = ref("");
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
</template>
