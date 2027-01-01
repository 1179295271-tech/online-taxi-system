<script setup lang="ts">
import { useRoute } from "vue-router";
import { useAuth } from "../../stores/auth";
import CityRide from "./CityRide.vue";

const route = useRoute();
const auth = useAuth();
</script>
<template>
  <CityRide
    :key="auth.user?.id"
    :reservation="route.query.trip === 'reservation'"
  />
</template>
