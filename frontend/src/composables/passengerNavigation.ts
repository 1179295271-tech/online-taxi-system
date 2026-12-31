import { ref } from "vue";

// The booking sheet owns its bottom action; other passenger screens retain tabs.
export const passengerNavigationHidden = ref(false);
