<script setup lang="ts">
import { ref } from "vue";
import { Lock } from "@element-plus/icons-vue";

defineProps<{ autocomplete: "current-password" | "new-password" }>();
const password = defineModel<string>({ required: true });
const visible = ref(false);
</script>
<template>
  <label for="password">密码</label>
  <div class="field">
    <Lock aria-hidden="true" />
    <input
      id="password"
      v-model="password"
      :type="visible ? 'text' : 'password'"
      :autocomplete="autocomplete"
      :placeholder="
        autocomplete === 'new-password' ? '请设置密码' : '请输入密码'
      "
      maxlength="128"
      required
    />
    <button
      type="button"
      aria-controls="password"
      :aria-label="visible ? '隐藏密码' : '显示密码'"
      @click="visible = !visible"
    >
      {{ visible ? "隐藏" : "显示" }}
    </button>
  </div>
</template>
<style scoped>
input::-ms-reveal {
  display: none;
}
</style>
