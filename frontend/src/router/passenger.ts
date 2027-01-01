import type { RouteRecordRaw } from "vue-router";

const planner = () => import("../views/passenger/Home.vue");
const meta = { passengerOnly: true };

export const passengerRoutes: RouteRecordRaw[] = [
  {
    path: "/passenger/simulation",
    component: () => import("../views/passenger/Simulation.vue"),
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
    component: () => import("../views/passenger/RideHome.vue"),
    meta,
  },
  {
    path: "/passenger/contacts",
    component: () => import("../views/passenger/Contacts.vue"),
    meta,
  },
  {
    path: "/passenger/reservation",
    component: planner,
    props: { reservation: true, regular: true },
    meta,
  },
  {
    path: "/passenger/history",
    component: () => import("../views/passenger/History.vue"),
    meta,
  },
  {
    path: "/passenger/book",
    component: planner,
    props: { regular: true },
    meta,
  },
  {
    path: "/passenger/book-reservation",
    component: planner,
    props: { regular: true, reservation: true },
    meta,
  },
  {
    path: "/passenger/orders/:id",
    component: () => import("../views/passenger/Detail.vue"),
    meta,
  },
];
