<script setup lang="ts">
import { useAuth } from "../../stores/auth";
import { roleNames } from "../../router/access";
const user = useAuth().user;
</script>
<template>
  <h1>个人资料</h1>
  <section v-if="user" class="panel">
    <h2>{{ user.display_name }}</h2>
    <p>{{ roleNames[user.role] }} · {{ user.phone }}</p>
    <p>
      实名状态　{{
        user.identity_status === "APPROVED" ? "已通过" : "未通过或待审核"
      }}
    </p>
  </section>
</template>
