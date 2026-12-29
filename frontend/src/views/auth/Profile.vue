<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElButton, ElInput, ElMessage } from "element-plus";
import "element-plus/theme-chalk/el-input.css";
import "element-plus/theme-chalk/el-button.css";
import {
  me,
  updateProfile,
  uploadPrivateFile,
  submitIdentity,
} from "../../api/auth";
import { useAuth } from "../../stores/auth";
import PrivateImageInput from "../../components/PrivateImageInput.vue";
import { roleNames } from "../../router/access";

const auth = useAuth();
const name = ref(auth.user?.display_name ?? "");
const realName = ref("");
const photo = ref<File>();
const fileId = ref("");
const saving = ref(false);
const submitting = ref(false);
const status = computed(
  () =>
    auth.user?.identity_review?.status ??
    (auth.user?.identity_status === "APPROVED" ? "APPROVED" : "NEW"),
);
const labels = {
  NEW: "尚未提交",
  PENDING: "待人工审核",
  APPROVED: "已通过",
  REJECTED: "已退回",
};

async function refresh() {
  const current = await me();
  if (auth.user?.id === current.id) auth.user = current;
}
onMounted(() => {
  refresh().catch(() => {});
});

async function save() {
  if (!name.value.trim() || saving.value) return;
  saving.value = true;
  try {
    const updated = await updateProfile({
      display_name: name.value.trim(),
    });
    if (auth.user?.id !== updated.id) return;
    auth.user = updated;
    name.value = updated.display_name;
    ElMessage.success("显示名已保存");
  } catch {
    /* The HTTP client displays the server error. */
  } finally {
    saving.value = false;
  }
}

function selectPhoto(file?: File) {
  photo.value = file;
  fileId.value = "";
}

async function submit() {
  if (!photo.value || !realName.value.trim() || submitting.value) return;
  submitting.value = true;
  try {
    if (!fileId.value) {
      fileId.value = (await uploadPrivateFile(photo.value, "IDENTITY")).file_id;
    }
    const review = await submitIdentity({
      real_name: realName.value.trim(),
      file_id: fileId.value,
    });
    if (auth.user) {
      auth.user.identity_review = review;
      auth.user.identity_status = review.status;
    }
    realName.value = "";
    photo.value = undefined;
    fileId.value = "";
    ElMessage.success("实名材料已提交");
  } catch {
    await refresh().catch(() => {});
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <h1>个人资料</h1>
  <div v-if="auth.user" class="profile-sections">
    <section class="panel">
      <h2>账户资料</h2>
      <p>{{ roleNames[auth.user.role] }} · {{ auth.user.phone }}</p>
      <form @submit.prevent="save">
        <label for="display-name">显示名</label>
        <el-input id="display-name" v-model="name" maxlength="64" required />
        <el-button
          type="primary"
          native-type="submit"
          :loading="saving"
          :disabled="!name.trim() || name.trim() === auth.user.display_name"
          >保存资料</el-button
        >
      </form>
    </section>
    <section v-if="auth.user.role === 'DRIVER'" class="panel">
      <h2>司机实名认证</h2>
      <p role="status">实名状态 · {{ labels[status] }}</p>
      <p v-if="status === 'REJECTED'">
        退回原因 · {{ auth.user.identity_review?.opinion }}
      </p>
      <form
        v-if="status === 'NEW' || status === 'REJECTED'"
        @submit.prevent="submit"
      >
        <label for="real-name">真实姓名</label>
        <el-input
          id="real-name"
          v-model="realName"
          maxlength="64"
          required
          :disabled="submitting"
        />
        <PrivateImageInput
          id="identity-photo"
          label="身份证明图片"
          :disabled="submitting"
          @select="selectPhoto"
        />
        <el-button
          type="primary"
          native-type="submit"
          :loading="submitting"
          :disabled="!photo || !realName.trim()"
          >提交审核</el-button
        >
      </form>
    </section>
  </div>
</template>

<style scoped>
.profile-sections {
  display: grid;
  gap: 1rem;
  max-width: 40rem;
}
.profile-sections form {
  display: grid;
  gap: 0.7rem;
}
.profile-sections button {
  justify-self: start;
}
.profile-sections input {
  max-width: 100%;
}
</style>
