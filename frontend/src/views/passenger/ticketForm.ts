import { computed, onScopeDispose, ref, shallowRef } from "vue";
import type { Types } from "../../api/http";
import { uploadPrivateFile } from "../../api/auth";
import { createTicket, appendTicket } from "../../api/passengerServices";
import { orderFailure } from "./orderCommand";

export const ticketNames: Record<Types["TicketType"], string> = {
  REFUND: "申请退款",
  COMPLAINT: "服务投诉",
  LOST_ITEM: "遗失物品找回",
  NO_SHOW: "爽约反馈",
  APPEAL: "申诉",
  TERMINATE: "申请异常终止",
};
export const statuses: Record<Types["TicketStatus"], string> = {
  OPEN: "待受理",
  PROCESSING: "处理中",
  RESOLVED: "已结单",
};
export function useTicketForm(
  orderId: string,
  ticketId: string | undefined,
  done: (message: string) => void,
) {
  const content = ref("");
  const kind = ref<Types["TicketType"]>("COMPLAINT");
  const file = shallowRef<File>();
  const busy = ref(false);
  const error = ref("");
  const uncertain = ref(false);
  const length = computed(() => Array.from(content.value.trim()).length);
  const invalidFile = computed(
    () =>
      file.value &&
      (!["image/png", "image/jpeg"].includes(file.value.type) ||
        file.value.size > 5 * 1024 * 1024),
  );
  const valid = computed(
    () => length.value > 0 && length.value <= 2000 && !invalidFile.value,
  );
  let live = true;
  let uploaded: { file: File; id: string } | undefined;
  onScopeDispose(() => {
    live = false;
  });
  async function submit() {
    if (!live || busy.value || !valid.value || uncertain.value) return;
    busy.value = true;
    error.value = "";
    let sent = false;
    try {
      const text = content.value.trim();
      const evidence = file.value;
      if (evidence && uploaded?.file !== evidence) {
        const result = await uploadPrivateFile(evidence, "EVIDENCE");
        if (!live) return;
        uploaded = { file: evidence, id: result.file_id };
      }
      const id = evidence ? uploaded?.id : undefined;
      sent = true;
      if (ticketId) {
        await appendTicket(ticketId, {
          event_type: id ? "EVIDENCE" : "COMMENT",
          file_id: id ?? null,
          content: text,
        });
      } else {
        await createTicket({
          order_id: orderId,
          ticket_type: kind.value,
          content: text,
          evidence_file_ids: id ? [id] : [],
        });
      }
      if (!live) return;
      content.value = "";
      file.value = uploaded = undefined;
      done(ticketId ? "已补充工单。" : "工单已提交。");
    } catch (e) {
      if (!live) return;
      const failure = orderFailure(e);
      uncertain.value = sent && failure.uncertain;
      error.value = uncertain.value
        ? "提交结果未确认，请先刷新工单核对，避免重复提交。"
        : failure.detail?.message || "提交失败，已保留输入。";
    } finally {
      busy.value = false;
    }
  }
  return {
    content,
    kind,
    file,
    busy,
    error,
    length,
    invalidFile,
    valid,
    uncertain,
    submit,
  };
}
