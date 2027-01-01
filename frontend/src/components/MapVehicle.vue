<script setup lang="ts">
import { useVehicleStyle } from "../composables/mapVehicle";
import type { Point } from "../types/passenger";
import type { camera } from "./mapGeometry";

const props = defineProps<{
  position: Point;
  frame: ReturnType<typeof camera>;
  stale?: boolean;
}>();
const style = useVehicleStyle(props);
</script>
<template>
  <div class="vehicle-layer" :style="style"><slot /></div>
</template>
<style scoped>
.vehicle-layer {
  position: absolute;
  inset: 0;
  pointer-events: none;
  will-change: transform;
}
@media (prefers-reduced-motion: reduce) {
  .vehicle-layer {
    transition: none !important;
  }
}
</style>
