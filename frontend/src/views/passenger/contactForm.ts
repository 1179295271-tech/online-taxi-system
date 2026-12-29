import { ref } from "vue";
import type { Types } from "../../api/http";

export function normalizeContact(form: Types["ContactInput"]) {
  return { name: form.name.trim(), phone: form.phone.trim() };
}

export function contactError(form: Types["ContactInput"]) {
  const { name, phone } = normalizeContact(form);
  if (!name) return "请输入联系人姓名";
  if (Array.from(name).length > 64) return "姓名不能超过 64 个字符";
  if (!/^1[0-9]{10}$/.test(phone)) return "请输入 11 位有效手机号";
  return "";
}

// A single shared write guard for saves and deletes, not just a disabled button.
export function useContactWrite() {
  const busy = ref(false);
  async function run(work: () => Promise<void>) {
    if (busy.value) return;
    busy.value = true;
    try {
      await work();
    } finally {
      busy.value = false;
    }
  }
  return { busy, run };
}
