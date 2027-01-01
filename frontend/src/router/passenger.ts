import { useAuth } from "../stores/auth";
import type { RouteRecordRaw } from "vue-router";

const meta = { passengerOnly: true };

export const passengerRoutes: RouteRecordRaw[] = [
  {
    path: "/passenger/simulation",
    redirect: (to) => ({
      path: "/passenger",
      query: { ...to.query, mode: "simulation" },
    }),
    meta,
  },
  {
    path: "/passenger/me",
    component: () => import("../views/passenger/Me.vue"),
    meta,
  },
  {
    path: "/passenger/after-sales",
    component: () => import("../views/passenger/AfterSales.vue"),
    meta,
  },
  {
    path: "/passenger/simulator",
    beforeEnter: () => useAuth().demo || "/passenger",
    component: () => import("../views/passenger/Simulator.vue"),
    meta,
  },
  {
    path: "/share",
    component: () => import("../views/passenger/SharedTrip.vue"),
  },
  {
    path: "/passenger/tickets",
    component: () => import("../views/passenger/Tickets.vue"),
    meta,
  },
  {
    path: "/passenger",
    component: () => import("../views/passenger/Home.vue"),
    meta,
  },
  {
    path: "/passenger/contacts",
    component: () => import("../views/passenger/Contacts.vue"),
    meta,
  },
  {
    path: "/passenger/reservation",
    redirect: (to) => ({
      path: "/passenger",
      query: { ...to.query, trip: "reservation" },
    }),
    meta,
  },
  {
    path: "/passenger/history",
    component: () => import("../views/passenger/History.vue"),
    meta,
  },
  {
    path: "/passenger/book",
    redirect: "/passenger",
    meta,
  },
  {
    path: "/passenger/book-reservation",
    redirect: (to) => ({
      path: "/passenger",
      query: { ...to.query, trip: "reservation" },
    }),
    meta,
  },
  {
    path: "/passenger/orders/:id",
    component: () => import("../views/passenger/Detail.vue"),
    meta,
  },
];
