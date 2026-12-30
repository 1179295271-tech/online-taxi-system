import { computed, onScopeDispose, reactive, ref, watch } from "vue";
import type { Types } from "../../api/http";
import { submitReview } from "../../api/passenger";
import { isOrderId, orderFailure, requestKey } from "./orderCommand";

export function useReview(context: {
  order: () => Types["OrderDTO"] | undefined;
  passenger: () => string | undefined;
  blocked: () => boolean;
  refresh: () => Promise<void>;
  unavailable: () => void;
}) {
  const { order, passenger } = context;
  const score = ref(0);
  const content = ref("");
  const length = computed(() => Array.from(content.value.trim()).length);
  const busy = ref(false);
  const confirmed = ref(false);
  const error = ref("");
  const retry = ref(false);
  let pending: { key: string; body: Types["ReviewInput"] } | undefined;
  let generation = 0;
  function reset() {
    generation++;
    busy.value = confirmed.value = retry.value = false;
    score.value = 0;
    content.value = error.value = "";
    pending = undefined;
  }
  watch(
    [
      passenger,
      () => order()?.id,
      () => order()?.review_status,
      () => order()?.status,
    ],
    reset,
    { flush: "sync" },
  );
  onScopeDispose(reset);

  const valid = computed(
    () =>
      Number.isInteger(score.value) &&
      score.value >= 1 &&
      score.value <= 5 &&
      length.value <= 1000,
  );

  async function submit() {
    const target = order();
    if (
      !passenger() ||
      !target ||
      !isOrderId(target.id) ||
      target.status !== "COMPLETED" ||
      target.review_status !== "AVAILABLE" ||
      !valid.value ||
      busy.value ||
      confirmed.value ||
      context.blocked()
    )
      return;

    // Keep the original request only in memory. A reload reads the server's review_status.
    pending ??= {
      key: requestKey(),
      body: { score: score.value, content: content.value.trim() || null },
    };
    const current = generation;
    busy.value = true;
    error.value = "";
    try {
      await submitReview(target.id, pending.body, pending.key);
      if (current !== generation) return;
      confirmed.value = true;
    } catch (e) {
      if (current !== generation) return;
      const { detail, uncertain, unavailable } = orderFailure(e);
      if (unavailable) {
        context.unavailable();
        return;
      }
      if (detail?.code === "REVIEW_ALREADY_EXISTS") {
        confirmed.value = true;
      } else if (uncertain) {
        retry.value = true;
        error.value = "暂未确认提交结果。若仍未评价，可重试原请求。";
      } else {
        retry.value = false;
        pending = undefined;
        error.value = detail?.message || "提交失败，请核对后重试。";
      }
    } finally {
      if (current === generation) busy.value = false;
    }
    if (confirmed.value) {
      content.value = "";
      pending = undefined;
      retry.value = false;
    }
    await context.refresh();
  }
  return reactive({
    score,
    content,
    length,
    valid,
    busy,
    confirmed,
    error,
    retry,
    submit,
  });
}
