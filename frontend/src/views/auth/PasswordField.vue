<script setup lang="ts">
import { computed, ref, watchEffect } from "vue";
import { Hide, Lock, View } from "@element-plus/icons-vue";

const props = defineProps<{
  autocomplete: "current-password" | "new-password";
}>();
const password = defineModel<string>({ required: true });
const visible = ref(false);
const input = ref<HTMLInputElement>();
const punctuation = `.,;:!?'"()_-`;
const registration = computed(() => props.autocomplete === "new-password");
const error = computed(() => {
  if (!registration.value || !password.value) return "";
  if (
    [...password.value].some(
      (ch) => !/[A-Za-z0-9]/.test(ch) && !punctuation.includes(ch),
    )
  )
    return `请使用英文字母、数字或半角标点 ${punctuation}`;
  if (password.value.length < 6) return "密码少于 6 位。";
  if (password.value.length > 16) return "密码超过 16 位。";
  return "";
});
watchEffect(() => input.value?.setCustomValidity(error.value));
</script>
<template>
  <label for="password">密码</label>
  <div class="field">
    <Lock aria-hidden="true" />
    <input
      id="password"
      ref="input"
      :minlength="registration ? 6 : undefined"
      :aria-invalid="!!error"
      :aria-describedby="
        registration ? 'password-policy password-error' : undefined
      "
      v-model="password"
      :type="visible ? 'text' : 'password'"
      :autocomplete="autocomplete"
      :placeholder="
        autocomplete === 'new-password' ? '请设置密码' : '请输入密码'
      "
      :maxlength="registration ? undefined : 128"
      required
    />
    <button
      type="button"
      class="visibility-button"
      aria-controls="password"
      :title="visible ? '隐藏密码' : '显示密码'"
      :aria-label="visible ? '隐藏密码' : '显示密码'"
      @click="visible = !visible"
    >
      <View v-if="visible" aria-hidden="true" /><Hide
        v-else
        aria-hidden="true"
      />
    </button>
  </div>
  <template v-if="registration">
    <small id="password-policy">密码要求6-16位。</small>
    <small id="password-error" aria-live="polite">{{ error }}</small>
  </template>
</template>
<style scoped>
.visibility-button {
  display: grid;
  place-items: center;
  min-width: 36px;
  min-height: 40px;
}
#password-error:not(:empty) {
  color: #a13529;
}
input::-ms-reveal {
  display: none;
}
</style>
