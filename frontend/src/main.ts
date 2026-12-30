import { createApp } from "vue";
import { createPinia } from "pinia";
import "element-plus/theme-chalk/base.css";
import "element-plus/theme-chalk/el-message.css";
import "element-plus/theme-chalk/el-icon.css";
import "./styles/base.css";
import App from "./App.vue";
import { router } from "./router";
import { useAuth } from "./stores/auth";
import { health } from "./api/auth";

async function boot() {
  const app = createApp(App);
  app.use(createPinia());
  const session = useAuth();
  window.addEventListener("session-expired", () => {
    session.clear();
    void router.replace("/login");
  });
  if (location.pathname !== "/share")
    await Promise.all([
      session.restore(),
      health()
        .then((h) => {
          session.demo = h.demo;
        })
        .catch(() => {}),
    ]);
  app.use(router);
  await router.isReady();
  app.mount("#app");
}
void boot();
