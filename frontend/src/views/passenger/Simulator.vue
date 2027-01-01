<script setup lang="ts">
import { computed, ref } from "vue";
import { useCity } from "../../composables/useCity";
import { cityApi } from "../../api/city";
import DemoJourney from "../../components/DemoJourney.vue";
const { scene, active, busy, message, run, respond, refresh } = useCity();
const count = ref(8);
const latest = computed(() => active.value ?? scene.value?.orders[0]);
const demonstrable = computed(
  () =>
    latest.value?.driver &&
    scene.value?.drivers.some(
      (d) => d.id === latest.value!.driver!.id && d.simulated && d.controllable,
    ),
);
const idle = computed(
  () => scene.value?.drivers.filter((d) => d.state === "IDLE").length ?? 0,
);
async function automatic(value: boolean) {
  if (scene.value) {
    const updated = await run(() => cityApi.automatic(scene.value!.id, value));
    if (updated) scene.value = updated;
  }
}
async function strategy(mode: "PLATFORM" | "HALL") {
  if (scene.value) {
    const updated = await run(() => cityApi.mode(scene.value!.id, mode));
    if (updated) scene.value = updated;
  }
}
async function recreate() {
  if (scene.value) {
    const result = await run(() =>
      cityApi.create({
        city: scene.value!.city,
        center: scene.value!.center,
        drivers: count.value,
        mode: "PLATFORM",
        automatic: false,
        seed: 42,
      }),
    );
    if (result) scene.value = result;
  }
}
async function copy() {
  try {
    await navigator.clipboard.writeText(scene.value!.id);
    message.value = "场景码已复制";
  } catch {
    message.value = "复制失败，请手动复制场景码";
  }
}
</script>
<template>
  <div class="ride-experience">
    <div class="ride-heading">
      <div>
        <span class="eyebrow">仅开发演示</span>
        <h1>模拟车队工具</h1>
        <p>控制模拟司机以验证接单流程。司机账号在自己的工作台设置接单方式。</p>
      </div>
      <RouterLink class="outline" to="/passenger">返回叫车</RouterLink>
    </div>
    <p role="alert" v-if="message" class="ride-message">{{ message }}</p>
    <section class="card">
      <h2>分步演示操作</h2>
      <p>
        先在乘客首页下单，等待模拟司机接单，再在下面逐步完成接驾和送达。送达后进入订单详情测试支付、评价。
      </p>
      <p>需要讲解派单与接单时，先关闭“自动应答”；首页会保留此选择。</p>
    </section>
    <DemoJourney
      v-if="scene && latest && demonstrable"
      :key="latest.id"
      :scene-id="scene.id"
      :order="latest"
    />
    <p v-else-if="latest">
      当前订单{{
        latest.display_status
      }}，请先在下方接受模拟司机指派。真人司机账号的行程不由此工具控制。
    </p>
    <template v-if="scene"
      ><section class="card">
        <div class="section-title">
          <h2>{{ scene.city }} · {{ scene.drivers.length }} 名司机</h2>
          <span>{{ idle }} 名空闲</span>
        </div>
        <div class="scene-code">
          <span>司机加入场景码</span><code>{{ scene.id }}</code
          ><button @click="copy">复制</button>
        </div>
        <div class="city-toolbar">
          <button
            class="orange"
            :disabled="busy"
            @click="automatic(!scene.automatic)"
          >
            {{
              scene.automatic
                ? "关闭自动应答，改为手动"
                : "开启模拟司机自动应答"
            }}</button
          ><span class="fine">{{
            scene.automatic
              ? "平台指派后，模拟司机约 4–8 秒接受"
              : "可在下方逐个接受或拒绝指派"
          }}</span>
        </div>
        <details>
          <summary>模拟调度与车队设置</summary>
          <p class="fine">
            仅改变模拟司机的默认策略，加入的司机账号使用本人接单偏好。更换策略或车队前须完成或取消当前行程。
          </p>
          <div class="city-toolbar">
            <button
              class="outline"
              :disabled="busy || !!active"
              @click="strategy('PLATFORM')"
            >
              模拟司机参与平台匹配</button
            ><button
              class="outline"
              :disabled="busy || !!active"
              @click="strategy('HALL')"
            >
              模拟司机仅手动接取</button
            ><label
              >司机数量
              <select v-model.number="count">
                <option v-for="n in [4, 8, 12, 16, 20]" :key="n">
                  {{ n }}
                </option>
              </select></label
            ><button
              :disabled="busy || !!active"
              class="outline"
              @click="recreate"
            >
              重建车队
            </button>
          </div>
        </details>
      </section>
      <section class="card" style="margin-top: 18px">
        <h2>司机模拟控制台</h2>
        <p class="fine">实时订单由后端服务校验。乘客页面不再设置派单方式。</p>
        <div class="driver-cards">
          <article v-for="d in scene.drivers" :key="d.id">
            <div class="driver-top">
              <span class="driver-avatar">{{ d.name[0] }}</span>
              <div>
                <b>{{ d.name }}</b
                ><small
                  >★ {{ d.rating.toFixed(2) }} ·
                  {{ d.simulated ? "模拟司机" : "司机账号" }}</small
                >
              </div>
              <span class="driver-state">{{
                {
                  IDLE: "空闲",
                  OFFERED: "待应答",
                  BUSY: "服务中",
                  OFFLINE: "离线",
                }[d.state]
              }}</span>
            </div>
            <p class="fine">
              {{ d.preference === "PLATFORM" ? "平台匹配" : "自主接取" }} · 车型
              {{ d.vehicle_type_id }}
            </p>
            <p v-if="d.pickup_s != null" class="pickup-metric">
              接驾 {{ Math.ceil(d.pickup_s / 60) }} 分钟 ·
              {{ ((d.pickup_m ?? 0) / 1000).toFixed(1) }} km
            </p>
            <div
              v-if="active && d.simulated && d.controllable"
              class="driver-actions"
            >
              <template v-if="d.state === 'OFFERED' && d.order_id === active.id"
                ><button
                  class="orange"
                  :disabled="busy"
                  @click="respond(d, active, 'ACCEPT')"
                >
                  接受指派</button
                ><button
                  class="outline"
                  :disabled="busy"
                  @click="respond(d, active, 'REJECT')"
                >
                  拒绝
                </button></template
              ><button
                v-else-if="
                  active.status === 'DISPATCHING' &&
                  d.state === 'IDLE' &&
                  d.vehicle_type_id === active.vehicle_type_id
                "
                class="orange"
                :disabled="busy"
                @click="respond(d, active, 'ACCEPT')"
              >
                模拟司机接取
              </button>
            </div>
          </article>
        </div>
      </section>
      <section class="card" style="margin-top: 18px">
        <h2>调度记录</h2>
        <p
          v-for="(event, i) in [...scene.trace].reverse().slice(0, 10)"
          :key="i"
          class="fine"
        >
          <b>{{ event.title }}</b> · {{ event.detail }}
        </p>
        <button class="outline" :disabled="busy" @click="refresh">
          刷新状态
        </button>
      </section></template
    >
    <section class="card" v-else>
      <h2>尚未创建城市车队</h2>
      <p>先回首页选择城市，再进入演示工具。</p>
    </section>
  </div>
</template>
<style src="../../styles/city-ride.css"></style>
