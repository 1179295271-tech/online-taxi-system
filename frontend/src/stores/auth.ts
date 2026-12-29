import { defineStore } from "pinia";
import { ref } from "vue";
import { credential, type Types } from "../api/http";
import * as auth from "../api/auth";
export const useAuth = defineStore("auth", () => {
  const user = ref<Types["Profile"] | null>(null);
  const demo = ref(false);
  function clear() {
    credential.clear();
    user.value = null;
  }
  async function restore() {
    if (!credential.read()) return;
    try {
      user.value = await auth.me();
    } catch {
      clear();
    }
  }
  async function signIn(body: Types["Credentials"]) {
    const session = await auth.login(body);
    credential.save(session.access_token);
    await restore();
  }
  async function signOut() {
    try {
      await auth.logout();
    } finally {
      clear();
    }
  }
  return { user, demo, clear, restore, signIn, signOut };
});
