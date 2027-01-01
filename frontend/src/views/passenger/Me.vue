<script setup lang="ts">
import { useRouter } from "vue-router";
import {
  User,
  Tickets,
  Timer,
  Wallet,
  Service,
  ChatDotRound,
  RefreshLeft,
  Setting,
  Lock,
  Location,
  Tools,
} from "@element-plus/icons-vue";
import { useAuth } from "../../stores/auth";
import SavedPlaces from "../../components/SavedPlaces.vue";
const auth = useAuth(),
  router = useRouter();
async function exit() {
  try {
    await auth.signOut();
  } finally {
    await router.replace("/login");
  }
}
const shortcuts = [
  { name: "全部订单", path: "/passenger/history", icon: Tickets },
  { name: "待出发", path: "/passenger/history?status=ACCEPTED", icon: Timer },
  {
    name: "待支付",
    path: "/passenger/history?status=WAIT_PAYMENT",
    icon: Wallet,
  },
  { name: "客服", path: "/passenger/after-sales", icon: Service },
];
</script>
<template>
  <div class="rider-me">
    <div class="me-top">
      <div class="me-avatar"><User /></div>
      <div>
        <h1>{{ auth.user?.display_name }}</h1>
        <p>{{ auth.user?.phone }} <span>同途出行，安心每一程</span></p>
      </div>
      <RouterLink to="/profile" aria-label="账户设置"><Setting /></RouterLink>
    </div>
    <section class="me-banner">
      <div>
        <span>我的出行</span><b>下一段旅程，从这里出发</b
        ><small>行程、账单与售后进度，一处查看</small>
      </div>
      <Location />
    </section>
    <section class="me-shortcuts">
      <RouterLink v-for="item in shortcuts" :key="item.name" :to="item.path"
        ><component :is="item.icon" /><span>{{ item.name }}</span></RouterLink
      >
    </section>
    <section class="me-services">
      <h2>订单与售后</h2>
      <RouterLink to="/passenger/after-sales?kind=COMPLAINT"
        ><span class="service-icon"><ChatDotRound /></span>
        <div><b>投诉与反馈</b><small>选择相关订单，提交问题与证据</small></div>
        <span>›</span></RouterLink
      ><RouterLink to="/passenger/after-sales?kind=REFUND"
        ><span class="service-icon orange"><RefreshLeft /></span>
        <div><b>申请退款</b><small>已支付行程的退款申请与审核</small></div>
        <span>›</span></RouterLink
      ><RouterLink to="/passenger/tickets"
        ><span class="service-icon blue"><Tickets /></span>
        <div>
          <b>售后处理进度</b><small>查看工单、补充材料与平台回复</small>
        </div>
        <span>›</span></RouterLink
      >
    </section>
    <section class="me-services">
      <h2>出行服务</h2>
      <SavedPlaces />
      <RouterLink to="/passenger/contacts"
        ><span class="service-icon"><Lock /></span>
        <div><b>安全联系人</b><small>维护紧急联系人，安心出行</small></div>
        <span>›</span></RouterLink
      ><RouterLink to="/profile"
        ><span class="service-icon blue"><User /></span>
        <div><b>个人资料与账户</b><small>昵称、实名信息与手机号</small></div>
        <span>›</span></RouterLink
      ><RouterLink v-if="auth.demo" to="/passenger/simulation"
        ><span class="service-icon grey"><Tools /></span>
        <div>
          <b>独立模拟场景</b
          ><small>创建场景、分享场景码，与司机端联合演示</small>
        </div>
        <span>›</span></RouterLink
      >
    </section>
    <button class="me-logout" @click="exit">退出登录</button>
  </div>
</template>
<style>
.rider-me {
  max-width: 840px;
  margin: auto;
}
.me-top {
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 25px 0 30px;
}
.me-avatar {
  width: 70px;
  height: 70px;
  border-radius: 50%;
  background: #ffe5d6;
  color: #ff8c4d;
  display: grid;
  place-items: center;
  border: 3px solid #fff;
}
.me-avatar svg {
  width: 37px;
}
.me-top h1 {
  margin: 0 0 5px;
  font-size: 25px;
}
.me-top p {
  color: #777f87;
  font-size: 13px;
  margin: 0;
}
.me-top p span {
  display: block;
  font-size: 11px;
  color: #a2a7ac;
  margin-top: 5px;
}
.me-top > a {
  margin-left: auto;
  color: #8d969e;
  box-shadow: none;
}
.me-top > a svg {
  width: 25px;
}
.me-banner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  background: linear-gradient(115deg, #fff2e3, #ffebe0);
  border-radius: 18px;
  padding: 24px;
  margin-bottom: 20px;
}
.me-banner > div {
  display: grid;
  gap: 8px;
}
.me-banner span {
  font-size: 12px;
  color: #d59469;
}
.me-banner b {
  font-size: 22px;
  color: #945d39;
}
.me-banner small {
  font-size: 11px;
  color: #b99a82;
}
.me-banner > svg {
  width: 65px;
  color: #ffbc90;
  transform: rotate(14deg);
  margin: 0 12px;
}
.me-shortcuts {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  background: #fff;
  padding: 24px 10px;
  border-radius: 18px;
  gap: 12px;
  margin-bottom: 20px;
}
.me-shortcuts a {
  display: grid;
  justify-items: center;
  gap: 11px;
  text-decoration: none;
  color: #454b52;
  font-size: 13px;
  box-shadow: none;
}
.me-shortcuts svg {
  width: 29px;
  height: 29px;
}
.me-services {
  padding: 20px 24px;
  border-radius: 18px;
  background: #fff;
  margin-bottom: 18px;
}
.me-services h2 {
  font-size: 15px;
  margin: 0 0 10px;
}
.me-services a {
  display: flex;
  align-items: center;
  gap: 13px;
  padding: 16px 0;
  border-bottom: 1px solid #f4f5f6;
  text-decoration: none;
  color: #394149;
  box-shadow: none;
}
.me-services a:last-child {
  border-bottom: none;
}
.service-icon {
  background: #eaf7f2;
  color: #46ad8b;
  border-radius: 12px;
  width: 41px;
  height: 41px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.service-icon svg {
  width: 22px;
}
.service-icon.orange {
  background: #fff0e6;
  color: #ef925b;
}
.service-icon.blue {
  background: #edf3fc;
  color: #7298c6;
}
.service-icon.grey {
  background: #f1f3f6;
  color: #8a95a4;
}
.me-services b {
  display: block;
  font-size: 14px;
  font-weight: 500;
}
.me-services small {
  display: block;
  font-size: 11px;
  color: #a4abb2;
  margin-top: 4px;
}
.me-services a > span:last-child {
  margin-left: auto;
  color: #bfc4c9;
  font-size: 23px;
}
.me-logout {
  width: 100%;
  color: #a6adb4;
  font-size: 12px;
  padding: 16px;
}
@media (max-width: 600px) {
  .me-top {
    padding-top: 14px;
    gap: 14px;
  }
  .me-top h1 {
    font-size: 22px;
  }
  .me-avatar {
    width: 57px;
    height: 57px;
  }
  .me-banner {
    padding: 21px 18px;
  }
  .me-banner b {
    font-size: 17px;
  }
  .me-banner > svg {
    width: 42px;
    margin-right: 0;
  }
  .me-services {
    padding: 18px;
  }
  .me-shortcuts {
    padding: 22px 10px;
  }
  .me-shortcuts a {
    font-size: 12px;
  }
}
</style>
