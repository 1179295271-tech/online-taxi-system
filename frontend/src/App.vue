<script setup lang="ts">
import { useAuth } from "./stores/auth";
import { useRouter } from "vue-router";
import { homes, roleNames } from "./router/access";
import Brand from "./components/Brand.vue";
import PassengerNav from "./components/PassengerNav.vue";
import DriverTracking from "./components/DriverTracking.vue";
const auth = useAuth();
const router = useRouter();
async function exit() {
  try {
    await auth.signOut();
  } catch {
    /* Local credentials are always cleared. */
  }
  await router.replace("/login");
}
</script>
<template>
  <main v-if="$route.path === '/share'" class="entry"><RouterView /></main>
  <template v-else-if="auth.user">
    <header v-if="auth.user.role !== 'PASSENGER'">
      <div class="bar">
        <Brand />
        <nav>
          <RouterLink :to="homes[auth.user.role]"
            >{{ roleNames[auth.user.role] }}首页</RouterLink
          >
          <RouterLink v-if="auth.user.role !== 'ADMIN'" to="/orders"
            >我的订单</RouterLink
          >
          <RouterLink to="/profile">个人资料</RouterLink>
        </nav>
        <button class="link" @click="exit">退出登录</button>
      </div>
    </header>
    <main
      :class="
        auth.user.role === 'PASSENGER'
          ? [
              'passenger-app',
              { 'passenger-subpage': $route.path !== '/passenger' },
            ]
          : 'workspace'
      "
    >
      <span class="tag" v-if="auth.demo && auth.user.role !== 'PASSENGER'"
        >本地演示</span
      ><DriverTracking
        v-if="auth.user.role === 'DRIVER'"
        :key="auth.user.id"
      /><RouterView />
    </main>
    <PassengerNav v-if="auth.user.role === 'PASSENGER'" />
  </template>
  <main
    v-else-if="$route.path === '/login' || $route.path === '/register'"
    class="entry"
  >
    <section class="auth-card" aria-label="同途出行账户">
      <Brand />
      <h1>网约车预约管理系统</h1>
      <nav class="auth-nav" aria-label="账户入口">
        <RouterLink to="/login">登录</RouterLink>
        <RouterLink to="/register">注册</RouterLink>
      </nav>
      <RouterView />
    </section>
  </main>
</template>
