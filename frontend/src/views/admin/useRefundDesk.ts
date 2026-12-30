import { ref, shallowRef } from "vue";
import { isAxiosError } from "axios";
import type { Types } from "../../api/http";
import {
  adminOrders,
  adminTickets,
  createRefund,
  getRefund,
  ticketDetail,
} from "../../api/admin";

export type RefundForm = {
  ticket_id: string;
  payment_id: string;
  amount: string;
  reason: string;
};

export function validRefundForm(form: RefundForm): string {
  if (!/^[1-9]\d{0,19}$/.test(form.ticket_id.trim())) return "请填写工单编号";
  if (!/^[1-9]\d{0,19}$/.test(form.payment_id.trim())) return "请填写支付编号";
  const amount = form.amount.trim();
  if (!/^(0|[1-9][0-9]*)\.[0-9]{2}$/.test(amount) || amount === "0.00")
    return "退款金额须为大于 0 的金额，格式如 3.00";
  const reason = form.reason.trim();
  if (!reason || Array.from(reason).length > 200)
    return "请填写不超过 200 字的退款原因";
  return "";
}

export function useRefundDesk() {
  const tickets = shallowRef<Types["TicketDTO"][]>([]);
  const ticket = shallowRef<Types["TicketDTO"]>();
  const order = shallowRef<Types["AdminOrderDTO"]>();
  const refund = shallowRef<Types["RefundDTO"]>();
  const busy = ref(false);
  const error = ref("");
  const notice = ref("");
  let pendingKey: { signature: string; key: string } | undefined;

  async function loadTickets() {
    try {
      tickets.value = (
        await adminTickets({ status: "RESOLVED", page_size: 50 })
      ).items;
    } catch {
      tickets.value = [];
    }
  }
  async function selectTicket(id: string) {
    error.value = "";
    order.value = undefined;
    try {
      const detail = await ticketDetail(id);
      ticket.value = detail;
      const page = await adminOrders({ order_id: detail.order_id });
      order.value = page.items[0];
    } catch {
      ticket.value = undefined;
      error.value = "工单不存在或无法读取。";
    }
  }
  async function submit(form: RefundForm) {
    const invalid = validRefundForm(form);
    if (invalid) {
      error.value = invalid;
      return;
    }
    const body: Types["RefundRequest"] = {
      ticket_id: form.ticket_id.trim(),
      payment_id: form.payment_id.trim(),
      amount: form.amount.trim(),
      reason: form.reason.trim(),
    };
    const signature = JSON.stringify(body);
    if (!pendingKey || pendingKey.signature !== signature)
      pendingKey = { signature, key: crypto.randomUUID() };
    busy.value = true;
    error.value = "";
    notice.value = "";
    try {
      refund.value = await createRefund(body, pendingKey.key);
      pendingKey = undefined;
      if (refund.value.status === "CONFIRMED") notice.value = "退款已确认。";
      else if (refund.value.status === "FAILED")
        notice.value =
          "退款失败：" + (refund.value.last_error || "渠道返回失败");
      else
        notice.value =
          "退款处理中或待核实，请稍后点击「刷新核实」；不要重复新建。";
    } catch (e) {
      const detail = isAxiosError<Types["ErrorResponse"]>(e)
        ? e.response?.data?.error
        : undefined;
      if (detail) {
        error.value = "退款未被受理：" + (detail.message || detail.code);
        pendingKey = undefined;
      } else {
        error.value =
          "退款结果未确认：请保留相同内容重试（沿用原请求键），或用退款编号刷新核实。";
      }
    } finally {
      busy.value = false;
    }
  }
  async function refreshRefund(id?: string) {
    const target = id?.trim() || refund.value?.id || "";
    if (!target) return;
    busy.value = true;
    error.value = "";
    try {
      refund.value = await getRefund(target);
    } catch {
      error.value = "退款查询失败，请重试。";
    } finally {
      busy.value = false;
    }
  }
  return {
    tickets,
    ticket,
    order,
    refund,
    busy,
    error,
    notice,
    loadTickets,
    selectTicket,
    submit,
    refreshRefund,
  };
}
