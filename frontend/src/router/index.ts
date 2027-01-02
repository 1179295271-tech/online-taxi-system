import { createRouter, createWebHistory } from "vue-router";
import { useAuth } from "../stores/auth";
import { redirect } from "./access";
import { passengerRoutes } from "./passenger";
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/register",
      component: () => import("../views/auth/Register.vue"),
    },
    { path: "/login", component: () => import("../views/auth/Login.vue") },
    ...passengerRoutes,
    { path: "/driver", component: () => import("../views/driver/Home.vue") },
    {
      path: "/driver/simulation/orders/:orderId(\\d+)",
      component: () => import("../components/DemoJourney.vue"),
      props: true,
    },
    {
      path: "/driver/simulation",
      component: () => import("../views/driver/CityDesk.vue"),
    },
    {
      path: "/driver/trip",
      component: () => import("../views/driver/Trip.vue"),
    },
    {
      path: "/driver/income",
      component: () => import("../views/driver/Income.vue"),
    },
    {
      path: "/driver/lost-items",
      component: () => import("../views/driver/LostItems.vue"),
    },
    {
      path: "/driver/reviews",
      component: () => import("../views/driver/Reviews.vue"),
    },
    { path: "/admin", component: () => import("../views/admin/Home.vue") },
    {
      path: "/admin/orders",
      component: () => import("../views/admin/Orders.vue"),
    },
    {
      path: "/admin/reports",
      component: () => import("../views/admin/Reports.vue"),
    },
    {
      path: "/admin/refunds",
      component: () => import("../views/admin/Refunds.vue"),
    },
    {
      path: "/admin/algorithm-runs",
      component: () => import("../views/admin/Experiments.vue"),
    },
    { path: "/profile", component: () => import("../views/auth/Profile.vue") },
    { path: "/orders", component: () => import("../views/order/Orders.vue") },
    { path: "/:pathMatch(.*)*", redirect: "/login" },
  ],
});
router.beforeEach((to) =>
  redirect(useAuth().user?.role, to.path, to.meta.passengerOnly === true),
);
