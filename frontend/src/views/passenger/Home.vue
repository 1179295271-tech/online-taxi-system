<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { useAuth } from "../../stores/auth";
import CityRide from "./CityRide.vue";

const route = useRoute();
const auth = useAuth();
const simulation = computed(
  () => auth.demo && route.query.mode === "simulation",
);
</script>
<template>
  <CityRide
    :key="auth.user?.id + ':' + simulation"
    :simulation="simulation"
    :reservation="!simulation && route.query.trip === 'reservation'"
  />
</template>
