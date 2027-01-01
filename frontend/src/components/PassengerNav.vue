<script setup lang="ts">
import { HomeFilled, Tickets, User, Service } from "@element-plus/icons-vue";
import { useRoute } from "vue-router";
import { passengerNavigationHidden } from "../composables/passengerNavigation";
const route = useRoute();
function destination(path: string) {
  const mode = route.query.mode;
  if (mode !== "simulation" && mode !== "SIMULATION") return path;
  if (path === "/passenger") return { path, query: { mode: "simulation" } };
  if (path === "/passenger/history")
    return { path, query: { mode: "SIMULATION" } };
  return path;
}
const items = [
  { path: "/passenger", name: "首页", icon: HomeFilled },
  { path: "/passenger/history", name: "行程", icon: Tickets },
  { path: "/passenger/after-sales", name: "客服", icon: Service },
  { path: "/passenger/me", name: "我的", icon: User },
];
</script>
<template>
  <nav
    v-if="!passengerNavigationHidden"
    class="passenger-nav"
    aria-label="乘客导航"
  >
    <RouterLink
      v-for="item in items"
      :key="item.path"
      :to="destination(item.path)"
      :class="{ current: route.path === item.path }"
      ><component :is="item.icon" /><span>{{ item.name }}</span></RouterLink
    >
  </nav>
</template>
<style>
.passenger-app {
  min-height: calc(100dvh - 76px);
  padding-bottom: 80px;
  color: #242b35;
}
.passenger-subpage {
  max-width: 1050px;
  margin: auto;
  padding: 30px 24px 100px;
}
.passenger-nav {
  position: fixed;
  bottom: 0;
  left: 50%;
  transform: translateX(-50%);
  width: min(100%, 1120px);
  height: 76px;
  z-index: 20;
  background: #fff;
  border: 1px solid #eceef0;
  box-shadow: 0 -6px 30px #28384506;
  display: flex;
  justify-content: space-around;
  align-items: center;
  gap: 0;
  padding-bottom: env(safe-area-inset-bottom);
  border-radius: 20px 20px 0 0;
}
.passenger-nav a {
  flex: 1;
  padding: 8px;
  display: grid;
  justify-items: center;
  gap: 3px;
  font-size: 11px;
  color: #80868d;
  box-shadow: none;
  font-weight: 500;
}
.passenger-nav svg {
  width: 24px;
  height: 24px;
}
.passenger-nav a.current {
  color: #fb793a;
}
@media (max-width: 600px) {
  .passenger-subpage {
    padding: 22px 16px 95px;
  }
  .passenger-nav {
    border-radius: 0;
    height: 70px;
  }
  .passenger-subpage h1 {
    font-size: 24px;
  }
}
</style>
