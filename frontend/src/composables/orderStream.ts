import { onScopeDispose, ref, watch } from "vue";
import { credential } from "../api/http";

// B09 司乘共享的订单订阅组件：按 A06 的 /api/v1/ws 协议鉴权、订阅、去重、丢弃低版本提示，
// 断线后退避重连并重新订阅（重连后的 resync 会触发调用方拉取权威快照）。
// 断线期间的 3 秒轮询由调用方按 connected 回退；事件只作变更提示，不携带业务载荷。

export type OrderNoticeType =
  | "order_changed"
  | "driver_position"
  | "payment_changed"
  | "resync_required";

export type OrderNotice = {
  type: OrderNoticeType;
  order_id: string;
  event_key?: string;
  event_id?: string;
  version?: number;
};

export type SocketLike = {
  send(data: string): void;
  close(code?: number): void;
  onopen: ((event: unknown) => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onclose: ((event: { code?: number }) => void) | null;
  onerror: ((event: unknown) => void) | null;
};

export type OrderStreamOptions = {
  token?: () => string | null | undefined;
  url?: () => string | undefined;
  version?: () => number | undefined;
  createSocket?: (url: string) => SocketLike | undefined;
  reconnectDelaysMs?: readonly number[];
  onNotice?: (notice: OrderNotice) => void;
};

export type StreamBlocked = "" | "auth" | "forbidden" | "protocol";

const DEFAULT_DELAYS = [1000, 2000, 4000, 8000, 15000] as const;
const MAX_SEEN_KEYS = 500;
const NOTICE_TYPES = new Set([
  "order_changed",
  "driver_position",
  "payment_changed",
]);

function readToken(): string | null {
  try {
    return credential.read() ?? null;
  } catch {
    return null;
  }
}

export function defaultSocketUrl(): string | undefined {
  if (typeof location === "undefined") return undefined;
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${location.host}/api/v1/ws`;
}

function defaultCreateSocket(url: string): SocketLike | undefined {
  if (typeof WebSocket !== "function") return undefined;
  return new WebSocket(url) as unknown as SocketLike;
}

export function useOrderStream(
  orderId: () => string | undefined,
  options: OrderStreamOptions = {},
) {
  const token = options.token ?? readToken;
  const url = options.url ?? defaultSocketUrl;
  const createSocket = options.createSocket ?? defaultCreateSocket;
  const version = options.version ?? (() => undefined);
  const delays = options.reconnectDelaysMs ?? DEFAULT_DELAYS;

  const connected = ref(false);
  const blocked = ref<StreamBlocked>("");
  let socket: SocketLike | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let attempt = 0;
  let generation = 0;
  let currentOrder = "";
  let active = false;
  let seen = new Set<string>();

  function clearRetry() {
    clearTimeout(timer);
    timer = undefined;
  }
  function dropSocket() {
    const old = socket;
    socket = undefined;
    if (!old) return;
    old.onopen = old.onmessage = old.onclose = old.onerror = null;
    try {
      old.close(1000);
    } catch {
      /* 已关闭 */
    }
  }
  function deactivate(reason: StreamBlocked) {
    active = false;
    clearRetry();
    generation++;
    dropSocket();
    connected.value = false;
    blocked.value = reason;
  }
  function scheduleRetry() {
    if (!active || blocked.value || timer !== undefined) return;
    const delay = delays[Math.min(attempt, delays.length - 1)];
    attempt += 1;
    timer = setTimeout(() => {
      timer = undefined;
      connect();
    }, delay);
  }
  function send(frame: unknown) {
    try {
      socket?.send(JSON.stringify(frame));
    } catch {
      /* 连接已断开，等待 onclose 统一重连 */
    }
  }
  function notify(notice: OrderNotice) {
    options.onNotice?.(notice);
  }
  function handleMessage(event: { data: unknown }) {
    if (typeof event.data !== "string") return;
    let message: Record<string, unknown>;
    try {
      const parsed: unknown = JSON.parse(event.data);
      if (typeof parsed !== "object" || parsed === null)
        throw new Error("bad frame");
      message = parsed as Record<string, unknown>;
    } catch {
      deactivate("protocol");
      return;
    }
    const type = message.type;
    if (type === "authenticated") {
      send({ type: "subscribe_order", order_id: currentOrder });
      return;
    }
    if (type === "subscribed") {
      if (message.order_id !== currentOrder) return;
      connected.value = true;
      attempt = 0;
      return;
    }
    if (message.order_id !== currentOrder) return;
    if (type === "resync_required") {
      notify({ type: "resync_required", order_id: currentOrder });
      return;
    }
    if (typeof type !== "string" || !NOTICE_TYPES.has(type)) {
      // 未知类型：保守地按权威快照恢复。
      notify({ type: "resync_required", order_id: currentOrder });
      return;
    }
    const key = typeof message.event_key === "string" ? message.event_key : "";
    const msgVersion =
      typeof message.version === "number" ? message.version : undefined;
    const shown = version();
    // 低版本事件丢弃：提示版本低于当前已展示的订单版本时不刷新。
    if (msgVersion !== undefined && shown !== undefined && msgVersion < shown)
      return;
    if (!key || msgVersion === undefined) {
      notify({ type: "resync_required", order_id: currentOrder });
      return;
    }
    if (seen.has(key)) return;
    if (seen.size >= MAX_SEEN_KEYS) seen.clear();
    seen.add(key);
    notify({
      type: type as OrderNoticeType,
      order_id: currentOrder,
      event_key: key,
      event_id:
        typeof message.event_id === "string" ? message.event_id : undefined,
      version: msgVersion,
    });
  }
  function connect() {
    if (!active || blocked.value || socket) return;
    clearRetry();
    const target = url();
    const accessToken = token();
    if (!currentOrder || !target || !accessToken) return;
    generation++;
    const current = generation;
    let created: SocketLike | undefined;
    try {
      created = createSocket(target);
    } catch {
      created = undefined;
    }
    if (!created) return;
    socket = created;
    connected.value = false;
    created.onopen = () => {
      if (current === generation)
        send({ type: "authenticate", access_token: accessToken });
    };
    created.onmessage = (event) => {
      if (current === generation) handleMessage(event);
    };
    created.onerror = () => {
      /* 等待 onclose 统一重连 */
    };
    created.onclose = (event) => {
      if (current !== generation) return;
      socket = undefined;
      connected.value = false;
      const code = event?.code ?? 0;
      if (code === 4401) return deactivate("auth");
      if (code === 4403) return deactivate("forbidden");
      if (code === 1008) return deactivate("protocol");
      scheduleRetry();
    };
  }
  watch(
    // 同一订单回读快照时对象会被替换。分别比较两个值，避免重订阅再次触发回读。
    [orderId, token],
    ([nextOrder]) => {
      const id = nextOrder ?? "";
      if (id !== currentOrder) {
        currentOrder = id;
        seen = new Set();
      }
      clearRetry();
      generation++;
      dropSocket();
      connected.value = false;
      blocked.value = "";
      attempt = 0;
      active = !!id && !!token();
      if (active) connect();
    },
    { immediate: true, flush: "sync" },
  );
  function resume() {
    if (typeof document !== "undefined" && document.hidden) return;
    if (active && !blocked.value && !socket && timer === undefined) {
      attempt = 0;
      connect();
    }
  }
  if (
    typeof window !== "undefined" &&
    typeof window.addEventListener === "function"
  ) {
    window.addEventListener("online", resume);
  }
  onScopeDispose(() => {
    active = false;
    clearRetry();
    generation++;
    dropSocket();
    connected.value = false;
    if (
      typeof window !== "undefined" &&
      typeof window.removeEventListener === "function"
    ) {
      window.removeEventListener("online", resume);
    }
  });
  return { connected, blocked };
}
