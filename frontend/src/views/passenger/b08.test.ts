import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, ref } from "vue";
import { uploadPrivateFile } from "../../api/auth";
import { downloadTrips, get, post, remove } from "../../api/http";
import {
  activeShares,
  createShare,
  exportTrips,
  listTickets,
  revokeShare,
} from "../../api/passengerServices";
import { redirect } from "../../router/access";
import { passengerRoutes } from "../../router/passenger";
import { useTicketForm } from "./ticketForm";
import { useSharedTrip } from "./useSharedTrip";

vi.mock("../../api/http", () => ({
  get: vi.fn(),
  post: vi.fn(),
  remove: vi.fn(),
  downloadTrips: vi.fn(),
}));
vi.mock("../../api/auth", () => ({ uploadPrivateFile: vi.fn() }));

let scope: ReturnType<typeof effectScope>;
beforeEach(() => {
  scope = effectScope();
});
afterEach(() => {
  scope.stop();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("访客仅可查看公开行程，工单路由限乘客", () => {
  const path = "/passenger/tickets";
  expect(
    passengerRoutes.find((r) => r.path === path)?.meta?.passengerOnly,
  ).toBe(true);
  expect(redirect(undefined, "/share")).toBe(true);
  expect(redirect(undefined, path, true)).toBe("/login");
  expect(redirect("DRIVER", path, true)).toBe("/driver");
  expect(redirect("PASSENGER", path, true)).toBe(true);
});

it("导出按已应用筛选，丢弃分页和外部参数", async () => {
  const query = {
    status: "COMPLETED" as const,
    order_type: "RESERVATION" as const,
    from: "2026-01-01T00:00:00+08:00",
    to: "2026-02-01T00:00:00+08:00",
  };
  const malicious = { ...query, page: 3, page_size: 5, passenger_id: "2" };
  await exportTrips(malicious, "pdf");
  expect(downloadTrips).toHaveBeenCalledWith({ ...query, format: "pdf" });
});

it("创建分享携带原请求键，撤销与查询按订单隔离", async () => {
  await createShare("9", "key");
  await activeShares("9", 2);
  await revokeShare("9", "1/2");
  expect(post).toHaveBeenCalledWith("/orders/9/shares", undefined, "key");
  expect(get).toHaveBeenCalledWith("/orders/9/shares", { page: 2 });
  expect(remove).toHaveBeenCalledWith("/orders/9/shares/1%2F2");
});

function visitor(initial = "#" + "a".repeat(43)) {
  vi.useFakeTimers();
  const doc = Object.assign(new EventTarget(), { hidden: false });
  vi.stubGlobal("document", doc);
  const hash = ref(initial);
  const view = scope.run(() => useSharedTrip(() => hash.value))!;
  return { hash, view, doc };
}
function trip(ms: number) {
  return {
    expires_at: new Date(Date.now() + ms).toISOString(),
    status: "DISPATCHING",
  };
}

it("非法片段不向后端发请求，切换链接丢弃旧结果", async () => {
  const { hash, view } = visitor("#bad");
  expect(view.invalid.value).toBe(true);
  expect(get).not.toHaveBeenCalled();
  let resolve!: (value: unknown) => void;
  vi.mocked(get)
    .mockReturnValueOnce(
      new Promise((r) => {
        resolve = r;
      }),
    )
    .mockResolvedValueOnce(trip(60000));
  hash.value = "#" + "a".repeat(43);
  hash.value = "#" + "b".repeat(43);
  await vi.advanceTimersByTimeAsync(0);
  resolve({ ...trip(50000), status: "CANCELLED" });
  await vi.advanceTimersByTimeAsync(0);
  expect(view.data.value?.status).toBe("DISPATCHING");
  expect(get).toHaveBeenLastCalledWith("/shares/" + "b".repeat(43));
});

it("到期立即清空，停止轮询", async () => {
  // 到期时刻在假时钟安装之后才计算：避免依赖真实时钟与假时钟安装之间的毫秒抖动。
  vi.mocked(get).mockImplementationOnce(async () => trip(3000));
  const { view } = visitor();
  await vi.advanceTimersByTimeAsync(2999);
  expect(view.data.value).toBeDefined();
  await vi.advanceTimersByTimeAsync(1);
  expect(view.data.value).toBeUndefined();
  expect(view.invalid.value).toBe(true);
  expect(vi.getTimerCount()).toBe(0);
});

it("离开页面不保留状态，恢复时重新检查撤销", async () => {
  vi.mocked(get)
    .mockResolvedValueOnce(trip(60000))
    .mockRejectedValueOnce({ isAxiosError: true, response: { status: 404 } });
  const { view, doc } = visitor();
  await vi.advanceTimersByTimeAsync(0);
  doc.hidden = true;
  doc.dispatchEvent(new Event("visibilitychange"));
  expect(view.data.value).toBeUndefined();
  await vi.advanceTimersByTimeAsync(15000);
  expect(get).toHaveBeenCalledTimes(1);
  doc.hidden = false;
  doc.dispatchEvent(new Event("visibilitychange"));
  await vi.advanceTimersByTimeAsync(0);
  expect(view.invalid.value).toBe(true);
  expect(vi.getTimerCount()).toBe(0);
});

it("网络失败清空旧数据，下次轮询恢复，离开后清理定时器", async () => {
  vi.mocked(get)
    .mockResolvedValueOnce(trip(60000))
    .mockRejectedValueOnce(new Error())
    .mockResolvedValueOnce(trip(60000));
  const { view } = visitor();
  await vi.advanceTimersByTimeAsync(15000);
  expect(view.failed.value).toBe(true);
  expect(view.data.value).toBeUndefined();
  await vi.advanceTimersByTimeAsync(15000);
  expect(view.failed.value).toBe(false);
  expect(view.data.value).toBeDefined();
  scope.stop();
  expect(vi.getTimerCount()).toBe(0);
});

const form = (id?: string) => scope.run(() => useTicketForm("9", id, vi.fn()))!;
const file = { type: "image/png", size: 500 } as File;

it("工单按字符和文件大小校验，防双击，按单查询", async () => {
  const f = form();
  f.content.value = "   ";
  expect(f.valid.value).toBe(false);
  f.content.value = "🚕".repeat(2001);
  expect(f.valid.value).toBe(false);
  f.content.value = "🚕".repeat(2000);
  expect(f.valid.value).toBe(true);
  f.file.value = { type: "image/png", size: 5242881 } as File;
  expect(f.valid.value).toBe(false);
  f.file.value = { type: "image/gif", size: 10 } as File;
  expect(f.valid.value).toBe(false);
  f.file.value = undefined;
  f.content.value = "  核对订单  ";
  await Promise.all([f.submit(), f.submit()]);
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith("/tickets", {
    ticket_type: "COMPLAINT",
    order_id: "9",
    content: "核对订单",
    evidence_file_ids: [],
  });
  await listTickets(1, "9", "OPEN");
  expect(get).toHaveBeenCalledWith("/tickets", {
    order_id: "9",
    page: 1,
    status: "OPEN",
  });
});

it("补交证据只传文件编号，明确失败后重试复用上传结果", async () => {
  const f = form("66");
  f.content.value = "说明";
  f.file.value = file;
  vi.mocked(uploadPrivateFile).mockResolvedValue({ file_id: "87" } as Awaited<
    ReturnType<typeof uploadPrivateFile>
  >);
  vi.mocked(post).mockRejectedValueOnce({
    isAxiosError: true,
    response: { status: 422 },
  });
  await f.submit();
  expect(f.uncertain.value).toBe(false);
  expect(f.content.value).toBe("说明");
  await f.submit();
  expect(uploadPrivateFile).toHaveBeenCalledTimes(1);
  expect(uploadPrivateFile).toHaveBeenCalledWith(file, "EVIDENCE");
  expect(post).toHaveBeenLastCalledWith("/tickets/66/events", {
    event_type: "EVIDENCE",
    content: "说明",
    file_id: "87",
  });
  expect(f.content.value).toBe("");
});

it("提交结果不确定时必须先核对，不能直接重复写入", async () => {
  const f = form();
  f.content.value = "核实";
  vi.mocked(post).mockRejectedValueOnce(new Error());
  await f.submit();
  expect(f.uncertain.value).toBe(true);
  expect(f.error.value).toContain("刷新工单核对");
  await f.submit();
  expect(post).toHaveBeenCalledTimes(1);
});

it("上传期间离开表单，不能向旧订单提交", async () => {
  const f = form();
  f.content.value = "核实";
  f.file.value = file;
  const task = f.submit();
  scope.stop();
  await task;
  expect(post).not.toHaveBeenCalled();
});
