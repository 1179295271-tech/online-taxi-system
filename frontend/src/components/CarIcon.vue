<script setup lang="ts">
defineProps<{ color?: string }>();
</script>
<template>
  <svg viewBox="0 0 120 58" aria-hidden="true" class="product-car">
    <ellipse cx="61" cy="48" rx="51" ry="5" fill="#23344a15" />
    <path
      d="m10 33 12-4 17-18h36l21 17 15 5 2 13H7z"
      :fill="color || '#d6dce3'"
      stroke="#7b8796"
      stroke-width="1.5"
    />
    <path d="m31 28 13-13h26l18 13z" fill="#425466" />
    <path d="M58 15v13" stroke="#c8d2dc" stroke-width="2" />
    <path
      d="M12 35h13m70 0h13"
      stroke="#fff7d7"
      stroke-width="4"
      stroke-linecap="round"
    />
    <path d="M41 33h11m12 0h10" stroke="#929eab" stroke-width="2" />
    <circle cx="29" cy="44" r="10" fill="#2d3748" />
    <circle cx="29" cy="44" r="5" fill="#bcc7d3" />
    <circle cx="91" cy="44" r="10" fill="#2d3748" />
    <circle cx="91" cy="44" r="5" fill="#bcc7d3" />
  </svg>
</template>
<style scoped>
.product-car {
  width: 90px;
  height: 48px;
  flex-shrink: 0;
}
</style>
