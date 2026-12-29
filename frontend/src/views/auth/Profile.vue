<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { UserFilled } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { me, updateProfile, uploadPrivateFile } from "../../api/auth";
import { privateImage, type Types } from "../../api/http";
import { roleNames } from "../../router/access";
import { useAuth } from "../../stores/auth";
import PhoneChangeForm from "./PhoneChangeForm.vue";
import IdentityForm from "./IdentityForm.vue";

const auth = useAuth();
const user = computed(() => auth.user);
const driver = computed(() => user.value?.role === "DRIVER");
const name = ref(user.value?.display_name ?? "");
const editing = ref(false);
const busy = ref(false);
const avatar = ref("");
const avatarDialog = ref<HTMLDialogElement>();
const changingPhone = ref(false);
function phoneSaved(profile: Types["Profile"]) {
  if (auth.user?.id === profile.id) auth.user = profile;
  changingPhone.value = false;
}
const choosing = ref<HTMLInputElement>();
const showForm = ref(false);
const review = computed(() => user.value?.identity_review);
const state = computed(
  () =>
    review.value?.status ??
    (user.value?.identity_status === "APPROVED" ? "APPROVED" : "NEW"),
);
const labels = {
  NEW: "未认证",
  PENDING: "待人工审核",
  APPROVED: "已认证",
  REJECTED: "已退回",
};
const canSubmit = computed(
  () => !user.value?.identity_details_complete || state.value === "REJECTED",
);
const legacy = computed(
  () =>
    !user.value?.identity_details_complete &&
    (review.value || state.value === "APPROVED"),
);
watch(
  () => user.value?.avatar_file_id,
  async (id, _, onCleanup) => {
    avatar.value = "";
    if (!id) return;
    let active = true,
      url = "";
    onCleanup(() => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    });
    try {
      const blob = await privateImage(id);
      if (active) {
        url = URL.createObjectURL(blob);
        avatar.value = url;
      }
    } catch {
      /* A failed private image request falls back to the default avatar. */
    }
  },
  { immediate: true },
);

async function refresh() {
  const data = await me();
  if (auth.user?.id === data.id) {
    auth.user = data;
    if (!editing.value) name.value = data.display_name;
  }
}
onMounted(() => {
  refresh().catch(() => {});
});
async function persist(body: Types["ProfileUpdate"]) {
  const data = await updateProfile(body);
  if (auth.user?.id === data.id) auth.user = data;
}
async function saveName() {
  if (!name.value.trim() || busy.value) return;
  busy.value = true;
  try {
    await persist({ display_name: name.value.trim() });
    editing.value = false;
    ElMessage.success("昵称已保存");
  } catch {
    /* Keep the input for retry. */
  } finally {
    busy.value = false;
  }
}
async function changeAvatar(e: Event) {
  const input = e.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || busy.value) return;
  if (file.size > 5 * 1024 * 1024) {
    ElMessage.error("图片不能超过 5 MiB");
    return;
  }
  busy.value = true;
  try {
    const uploaded = await uploadPrivateFile(file, "AVATAR");
    await persist({ avatar_file_id: uploaded.file_id });
    ElMessage.success("头像已更新");
  } catch {
    /* The HTTP client reports the failure. */
  } finally {
    busy.value = false;
  }
}
async function submitted(result: Types["IdentityReview"]) {
  showForm.value = false;
  if (auth.user) {
    auth.user.identity_review = result;
    auth.user.identity_status = result.status;
    auth.user.identity_details_complete = true;
  }
  await refresh().catch(() => {});
}
</script>
<template>
  <h1>个人资料</h1>
  <div v-if="user" class="profile">
    <section class="panel account" aria-label="账户资料">
      <div class="summary">
        <button
          type="button"
          class="avatar"
          aria-label="放大查看头像"
          @click="avatarDialog?.showModal()"
        >
          <img v-if="avatar" :src="avatar" alt="个人头像" /><UserFilled
            v-else
            aria-label="默认头像"
          />
        </button>
        <dialog
          ref="avatarDialog"
          class="avatar-dialog"
          aria-label="头像预览"
          @click.self="avatarDialog?.close()"
        >
          <div class="preview">
            <img v-if="avatar" :src="avatar" alt="完整个人头像" /><UserFilled
              v-else
              aria-label="默认头像"
            />
            <button autofocus type="button" @click="avatarDialog?.close()">
              关闭
            </button>
          </div>
        </dialog>
        <div class="person">
          <h2>{{ user.display_name || "司机" }}</h2>
          <p>{{ roleNames[user.role] }}账户</p>
        </div>
        <template v-if="user.role === 'PASSENGER'">
          <button
            class="action avatar-action"
            :disabled="busy"
            @click="choosing?.click()"
          >
            更换头像
          </button>
          <input
            ref="choosing"
            hidden
            type="file"
            aria-label="选择头像图片"
            accept="image/jpeg,image/png"
            @change="changeAvatar"
          />
        </template>
      </div>
      <div class="row">
        <span class="label">昵称</span>
        <form
          v-if="editing && user.role === 'PASSENGER'"
          class="edit"
          @submit.prevent="saveName"
        >
          <input
            v-model="name"
            aria-label="昵称"
            required
            maxlength="64"
            autofocus
          />
          <button type="submit" class="action" :disabled="busy || !name.trim()">
            保存
          </button>
          <button
            type="button"
            class="muted"
            :disabled="busy"
            @click="editing = false"
          >
            取消
          </button>
        </form>
        <template v-else
          ><span>{{ user.display_name || "提交实名资料后显示姓名" }}</span>
          <button
            v-if="user.role === 'PASSENGER'"
            class="action"
            :disabled="busy"
            @click="
              name = user.display_name;
              editing = true;
            "
          >
            修改昵称
          </button></template
        >
      </div>
      <template v-if="user.role === 'ADMIN'">
        <div class="row">
          <span class="label">工号</span><span>{{ user.employee_no }}</span>
        </div>
        <div class="row">
          <span class="label">所属部门</span><span>{{ user.department }}</span>
        </div>
      </template>
      <div class="row">
        <span class="label">手机号</span><span>{{ user.phone }}</span>
        <button
          v-if="user.role !== 'ADMIN' && !changingPhone"
          class="action"
          @click="changingPhone = true"
        >
          修改手机号
        </button>
      </div>
      <PhoneChangeForm
        v-if="user.role !== 'ADMIN' && changingPhone"
        @saved="phoneSaved"
        @cancel="changingPhone = false"
      />
      <div v-if="user.role !== 'ADMIN'" class="row">
        <span class="label">实名认证</span>
        <div class="status">
          <b>{{ labels[state] }}</b>
        </div>
        <button
          v-if="canSubmit"
          class="action"
          :aria-expanded="showForm"
          aria-controls="identity-form"
          @click="showForm = !showForm"
        >
          {{
            showForm
              ? "收起"
              : legacy
                ? "补充材料"
                : state === "REJECTED"
                  ? "重新提交"
                  : "去认证"
          }}
        </button>
      </div>
      <p v-if="state === 'REJECTED'" class="feedback">
        退回原因 · {{ review?.opinion }}
      </p>
    </section>
    <section
      v-if="showForm && canSubmit"
      id="identity-form"
      class="panel certificate"
    >
      <h2>{{ driver ? "司机实名认证" : "实名认证" }}</h2>
      <p v-if="legacy">已有记录可补充完整证件，提交后将重新审核。</p>
      <IdentityForm :driver="driver" @submitted="submitted" />
    </section>
  </div>
</template>
<style scoped>
.profile {
  max-width: 48rem;
  display: grid;
  gap: 18px;
}
.account {
  overflow: hidden;
  padding: 0;
}
.summary,
.row {
  display: flex;
  align-items: center;
  gap: 16px;
}
.summary {
  background: #edf5f0;
  padding: 24px 28px;
}
.avatar {
  width: 68px;
  height: 68px;
  flex: none;
  border-radius: 50%;
  background: #d2e6db;
  color: #477461;
  display: grid;
  place-items: center;
  overflow: hidden;
}
.avatar {
  padding: 0;
  cursor: zoom-in;
}
.avatar-dialog {
  border: 0;
  border-radius: 14px;
  padding: 14px;
  max-width: 90vw;
  color: #477461;
}
.avatar-dialog::backdrop {
  background: rgba(12, 27, 22, 0.7);
}
.preview {
  display: grid;
  gap: 12px;
  justify-items: center;
}
.preview img,
.preview svg {
  width: min(68vw, 32rem);
  height: min(62vh, 32rem);
  object-fit: contain;
}
.preview button {
  color: #106451;
  padding: 6px 20px;
}
.avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.avatar svg {
  width: 36px;
  height: 36px;
}
.person {
  min-width: 0;
  overflow-wrap: anywhere;
}
.person p {
  margin: 5px 0 0;
}
.action {
  margin-left: auto;
  color: #106451;
  font-weight: 600;
  white-space: nowrap;
}
.avatar-action {
  padding: 7px 12px;
  border: 1px solid #9bbdad;
  border-radius: 8px;
}
.row {
  min-height: 68px;
  margin: 0 28px;
  border-bottom: 1px solid #e5ece8;
  overflow-wrap: anywhere;
}
.row:last-child {
  border-bottom: 0;
}
.label {
  width: 5.2rem;
  flex: none;
  color: #4e655c;
}
.status {
  display: grid;
  gap: 2px;
}
.status b {
  font-weight: 550;
}
.muted {
  color: #52695f;
}
.edit {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1;
  min-width: 0;
}
.edit input {
  width: 100%;
  min-width: 0;
  border: 1px solid #b5c9bd;
  border-radius: 6px;
  padding: 6px 8px;
}
.edit button {
  white-space: nowrap;
}
.certificate h2 {
  margin-bottom: 18px;
}
.account .feedback {
  margin: 12px 28px 18px;
  color: #8c5120;
}
@media (max-width: 560px) {
  .summary {
    padding: 18px 16px;
    gap: 10px;
  }
  .avatar {
    width: 52px;
    height: 52px;
  }
  .row {
    gap: 8px;
    margin: 0 16px;
    min-height: 62px;
  }
  .label {
    width: 4.4rem;
  }
  .avatar-action {
    font-size: 0.85rem;
  }
  .edit {
    flex-wrap: wrap;
  }
  .edit input {
    width: auto;
    flex: 1;
  }
}
</style>
