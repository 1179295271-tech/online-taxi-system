<script setup lang="ts">
import { ref, watch, onScopeDispose } from "vue";
import { get, type Types } from "../../api/http";
import { useAuth } from "../../stores/auth";
import { useQuery } from "../passenger/useQuery";
import TicketItem from "../passenger/TicketItem.vue";
const auth = useAuth();
const page = ref(1);
const { data, load, loading, failed, reset } = useQuery(() =>
  get<Types["Page_TicketDTO_"]>("/tickets", {
    ticket_type: "LOST_ITEM",
    page: page.value,
  }),
);
watch(
  [() => auth.user?.id, page],
  () => {
    reset();
    if (auth.user?.role === "DRIVER") void load();
  },
  { immediate: true },
);
onScopeDispose(reset);
</script>
<template>
  <section class="panel">
    <h1>遗失物品找回</h1>
    <p v-if="loading" role="status">正在查询…</p>
    <p v-else-if="failed" role="alert">暂时无法读取找回请求。</p>
    <template v-else-if="data">
      <p v-if="!data.total">目前没有乘客向你发起找回请求。</p>
      <TicketItem
        v-for="ticket in data.items"
        :key="ticket.id"
        :ticket="ticket"
        @done="load()"
      />
      <button v-if="page > 1" @click="page--">上一页</button>
      <button v-if="page * data.page_size < data.total" @click="page++">
        下一页
      </button>
    </template>
    <button class="link" :disabled="loading" @click="load()">刷新进度</button>
  </section>
</template>
