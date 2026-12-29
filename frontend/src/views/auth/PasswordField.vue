<script setup lang="ts">
import { computed, ref, watchEffect } from "vue";
import { Lock } from "@element-plus/icons-vue";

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
    return "含有不支持的字符，请按上述规则修改密码。";
  if (password.value.length < 6) return "密码至少需要 6 位。";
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
  <template v-if="registration">
    <small id="password-policy"
      >6–128 位，可使用英文字母、数字和半角标点
      <code>{{ punctuation }}</code></small
    >
    <small id="password-error" aria-live="polite">{{ error }}</small>
  </template>
</template>
<style scoped>
#password-error:not(:empty) {
  color: #a13529;
}
input::-ms-reveal {
  display: none;
}
</style>
