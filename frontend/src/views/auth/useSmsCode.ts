import { ref, watch, onUnmounted } from "vue";
import axios from "axios";
import type { Types } from "../../api/http";

export function useSmsCode(
  deliver: (body: {
    phone: string;
    request_id: string;
  }) => Promise<Types["SmsChallengeInfo"]>,
) {
  const phone = ref("");
  const code = ref("");
  const challenge = ref("");
  const hint = ref("");
  const phoneError = ref("");
  const sending = ref(false);
  const seconds = ref(0);
  let active = true;
  let timer: ReturnType<typeof setInterval>;
  function countdown(duration: number) {
    clearInterval(timer);
    const until = Date.now() + duration * 1000;
    seconds.value = duration;
    timer = setInterval(() => {
      seconds.value = Math.max(0, Math.ceil((until - Date.now()) / 1000));
      if (!seconds.value) clearInterval(timer);
    }, 500);
  }
  watch(phone, () => {
    phoneError.value = "";
    challenge.value = hint.value = code.value = "";
    clearInterval(timer);
    seconds.value = 0;
  });
  onUnmounted(() => {
    active = false;
    clearInterval(timer);
  });
  function showPhoneConflict(err: unknown, recipient: string) {
    if (
      recipient !== phone.value ||
      !axios.isAxiosError(err) ||
      err.response?.data?.error?.code !== "PHONE_IN_USE"
    )
      return;
    phoneError.value = err.response.data.error.message;
    challenge.value = hint.value = code.value = "";
    clearInterval(timer);
    seconds.value = 0;
  }
  async function send() {
    if (sending.value || seconds.value || !/^1[0-9]{10}$/.test(phone.value))
      return;
    const recipient = phone.value;
    sending.value = true;
    try {
      const result = await deliver({
        phone: recipient,
        request_id: crypto.randomUUID(),
      });
      if (!active || phone.value !== recipient) return;
      challenge.value = result.challenge_id;
      code.value = "";
      hint.value = result.test_code
        ? "开发测试验证码：" + result.test_code
        : "验证码已发送，请查看短信";
      countdown(60);
    } catch (err) {
      if (!active) return;
      showPhoneConflict(err, recipient);
      if (
        phone.value === recipient &&
        axios.isAxiosError(err) &&
        err.response?.status === 429
      )
        countdown(err.response.data.error.details.retry_after_s);
    } finally {
      sending.value = false;
    }
  }
  return {
    phone,
    code,
    challenge,
    hint,
    phoneError,
    sending,
    seconds,
    send,
    showPhoneConflict,
  };
}
