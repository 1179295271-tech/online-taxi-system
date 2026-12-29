<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ElMessageBox } from "element-plus";
import "element-plus/theme-chalk/el-overlay.css";
import "element-plus/theme-chalk/el-button.css";
import "element-plus/theme-chalk/el-message-box.css";
import type { Types } from "../../api/http";
import {
  contacts,
  createContact,
  editContact,
  deleteContact,
} from "../../api/passenger";
import { contactError, normalizeContact, useContactWrite } from "./contactForm";
import { useQuery } from "./useQuery";

const { data: list, loading, failed, load } = useQuery(contacts);
const { busy, run } = useContactWrite();
const saving = ref(false);
const form = ref<Types["ContactInput"]>({ name: "", phone: "" });
const editing = ref<string>();
const error = ref("");
const notice = ref("");
onMounted(load);
function clearForm() {
  form.value = { name: "", phone: "" };
  editing.value = undefined;
  error.value = "";
}
function startEdit(contact: Types["Contact"]) {
  if (busy.value) return;
  editing.value = contact.id;
  form.value = { name: contact.name, phone: contact.phone };
  error.value = "";
  notice.value = "";
}
async function save() {
  if (busy.value) return;
  error.value = contactError(form.value);
  notice.value = "";
  if (error.value) return;
  await run(async () => {
    saving.value = true;
    try {
      const body = normalizeContact(form.value);
      if (editing.value) {
        await editContact(editing.value, body);
        notice.value = "联系人已更新";
      } else {
        await createContact(body);
        notice.value = "联系人已保存";
      }
      clearForm();
      await load();
    } catch {
      error.value = "保存未确认，请检查提示后重试。已保留表单内容。";
    } finally {
      saving.value = false;
    }
  });
}
async function remove(contact: Types["Contact"]) {
  await run(async () => {
    try {
      await ElMessageBox.confirm(
        `确定删除联系人「${contact.name}」？`,
        "删除联系人",
        {
          confirmButtonText: "删除",
          confirmButtonType: "danger",
          cancelButtonText: "取消",
          type: "warning",
        },
      );
    } catch {
      return;
    }
    notice.value = "";
    error.value = "";
    try {
      await deleteContact(contact.id);
      if (editing.value === contact.id) clearForm();
      notice.value = "联系人已删除";
      await load();
    } catch {
      error.value = "删除未确认，请刷新列表后重试。";
      await load();
    }
  });
}
</script>
<template>
  <h1>紧急联系人</h1>
  <div class="entries">
    <RouterLink to="/passenger">返回乘客首页</RouterLink>
    <RouterLink to="/profile">个人资料与实名状态</RouterLink>
  </div>
  <div class="columns contact-layout">
    <section class="panel">
      <div class="heading">
        <h2>我的联系人</h2>
        <button class="link" :disabled="busy || loading" @click="load">
          刷新
        </button>
      </div>
      <p v-if="loading" role="status">正在加载联系人…</p>
      <p v-else-if="failed" role="alert">联系人加载失败，请点击刷新重试。</p>
      <p v-else-if="!list?.length">暂无联系人，请添加一位紧急联系人。</p>
      <ul v-else class="contacts">
        <li v-for="contact in list" :key="contact.id">
          <div class="person">
            <b>{{ contact.name }}</b
            ><span>{{ contact.phone }}</span>
          </div>
          <div class="actions">
            <button class="link" :disabled="busy" @click="startEdit(contact)">
              编辑
            </button>
            <button class="danger" :disabled="busy" @click="remove(contact)">
              删除
            </button>
          </div>
        </li>
      </ul>
    </section>
    <section class="panel">
      <h2>{{ editing ? "编辑联系人" : "新增联系人" }}</h2>
      <form @submit.prevent="save" novalidate>
        <label for="contact-name">姓名</label>
        <input
          id="contact-name"
          v-model="form.name"
          placeholder="请输入姓名"
          autocomplete="off"
          :disabled="busy"
        />
        <label for="contact-phone">手机号</label>
        <input
          id="contact-phone"
          v-model="form.phone"
          placeholder="请输入 11 位手机号"
          inputmode="tel"
          type="tel"
          autocomplete="off"
          :disabled="busy"
        />
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="notice" class="success" role="status">{{ notice }}</p>
        <button class="primary" type="submit" :disabled="busy || loading">
          {{ saving ? "处理中…" : "保存联系人" }}
        </button>
        <button
          v-if="editing"
          type="button"
          class="link cancel"
          :disabled="busy"
          @click="clearForm"
        >
          取消编辑
        </button>
      </form>
    </section>
  </div>
</template>
<style scoped>
.entries {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 18px;
  clear: both;
}
.entries a {
  color: #106451;
}
.heading,
.contacts li,
.actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}
.contacts {
  padding: 0;
  margin: 12px 0 0;
  list-style: none;
}
.contacts li {
  border-bottom: 1px solid #e1e9e7;
  padding: 14px 0;
  flex-wrap: wrap;
}
.contacts li:last-child {
  border-bottom: none;
}
.person {
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
}
.person span {
  display: block;
  color: #59706a;
}
.actions {
  flex-shrink: 0;
}
.danger,
.panel .error {
  color: #aa3928;
}
.panel .success {
  color: #106451;
}
form label {
  display: block;
  margin: 14px 0 5px;
  font-weight: 600;
}
form input {
  width: 100%;
  border: 1px solid #d2dbd7;
  border-radius: 12px;
  padding: 10px 12px;
}
form input:focus-visible {
  outline: 2px solid #106451;
  outline-offset: 2px;
}
.cancel {
  margin-top: 12px;
}
</style>
