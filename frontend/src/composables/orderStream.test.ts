import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, ref } from "vue";
import { getOrder, listOrders } from "../api/order";
import { useTrip } from "../views/driver/useTrip";
import { sampleOrder } from "../views/passenger/fixtures";
import { positionFreshness } from "../views/passenger/trip";
import {
  defaultSocketUrl,
  useOrderStream,
  type OrderNotice,
  type SocketLike,
} from "./orderStream";

vi.mock("../api/order", () => ({
  listOrders: vi.fn(),
  getOrder: vi.fn(),
  arriveOrder: vi.fn(),
  startOrder: vi.fn(),
  endOrder: vi.fn(),
}));
vi.mock("../api/http", () => ({
  credential: { read: () => currentToken },
}));

let currentToken: string | null = null;

class FakeSocket implements SocketLike {
  static instances: FakeSocket[] = [];
  url: string;
  sent: string[] = [];
  closed: number | undefined;
  onopen: ((event: unknown) => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code?: number }) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  constructor(url: string) {
    this.url = url;
    FakeSocket.instances.push(this);
  }
  send(data: string) {
    this.sent.push(data);
  }
  close(code?: number) {
    this.closed = code;
  }
  open() {
    this.onopen?.({});
  }
  receive(message: unknown) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
  serverClose(code = 1006) {
    this.onclose?.({ code });
  }
  frames(): Record<string, unknown>[] {
    return this.sent.map((raw) => JSON.parse(raw) as Record<string, unknown>);
  }
}

let scope: ReturnType<typeof effectScope>;
const URL_ = "ws://example.test/api/v1/ws";

beforeEach(() => {
  scope = effectScope();
  FakeSocket.instances = [];
  currentToken = null;
  vi.useFakeTimers();
});
afterEach(() => {
  scope.stop();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function openStream(
  orderId: ReturnType<typeof ref<string | undefined>>,
  notices: OrderNotice[] = [],
  version?: ReturnType<typeof ref<number>>,
) {
  return scope.run(() =>
    useOrderStream(() => orderId.value, {
      token: () => "token-1",
      url: () => URL_,
      version: version ? () => version.value : undefined,
      createSocket: (url) => new FakeSocket(url),
      onNotice: (notice) => notices.push(notice),
    }),
  )!;
}

it("连接后先鉴权再订阅，收到 subscribed 才视为已连接并处理重同步提示", () => {
  const orderId = ref<string | undefined>("42");
  const notices: OrderNotice[] = [];
  const stream = openStream(orderId, notices);
  expect(FakeSocket.instances).toHaveLength(1);
  const socket = FakeSocket.instances[0];
  expect(socket.url).toBe(URL_);
  expect(socket.sent).toEqual([]);
  socket.open();
  expect(socket.frames()).toEqual([
    { type: "authenticate", access_token: "token-1" },
  ]);
  socket.receive({ type: "authenticated" });
  expect(socket.frames()[1]).toEqual({
    type: "subscribe_order",
    order_id: "42",
  });
  expect(stream.connected.value).toBe(false);
  socket.receive({ type: "subscribed", order_id: "42" });
  expect(stream.connected.value).toBe(true);
  socket.receive({ type: "resync_required", order_id: "42", version: 2 });
  expect(notices.map((notice) => notice.type)).toEqual(["resync_required"]);
});

it("按事件键去重、丢弃低版本提示，同版本多次位置提示仍通知，未知类型按重同步处理", () => {
  const orderId = ref<string | undefined>("42");
  const version = ref(3);
  const notices: OrderNotice[] = [];
  const stream = openStream(orderId, notices, version);
  const socket = FakeSocket.instances[0];
  socket.open();
  socket.receive({ type: "authenticated" });
  socket.receive({ type: "subscribed", order_id: "42" });
  socket.receive({
    type: "order_changed",
    order_id: "42",
    event_key: "order:42:4:ACCEPT",
    event_id: "8",
    version: 4,
  });
  socket.receive({
    type: "order_changed",
    order_id: "42",
    event_key: "order:42:4:ACCEPT",
    event_id: "8",
    version: 4,
  });
  expect(notices).toHaveLength(1);
  expect(notices[0]).toMatchObject({
    type: "order_changed",
    order_id: "42",
    event_key: "order:42:4:ACCEPT",
    event_id: "8",
    version: 4,
  });
  // 低于当前已展示版本 5 的提示被丢弃
  version.value = 5;
  socket.receive({
    type: "order_changed",
    order_id: "42",
    event_key: "order:42:4:START",
    event_id: "9",
    version: 4,
  });
  expect(notices).toHaveLength(1);
  // 同一版本的两次位置采样（不同事件键）都通知
  socket.receive({
    type: "driver_position",
    order_id: "42",
    event_key: "position:42:7:1",
    event_id: "10",
    version: 5,
  });
  socket.receive({
    type: "driver_position",
    order_id: "42",
    event_key: "position:42:7:2",
    event_id: "11",
    version: 5,
  });
  expect(notices.map((notice) => notice.type)).toEqual([
    "order_changed",
    "driver_position",
    "driver_position",
  ]);
  // 未知类型按重同步处理；其它订单的消息忽略
  socket.receive({ type: "something_else", order_id: "42" });
  expect(notices.at(-1)?.type).toBe("resync_required");
  socket.receive({
    type: "order_changed",
    order_id: "99",
    event_key: "order:99:1:X",
    version: 9,
  });
  expect(notices).toHaveLength(4);
  expect(stream.connected.value).toBe(true);
});

it("1013/网络断开按退避重连并重新订阅，重连后同一事件键不重复通知", () => {
  const orderId = ref<string | undefined>("42");
  const notices: OrderNotice[] = [];
  const stream = openStream(orderId, notices);
  const first = FakeSocket.instances[0];
  first.open();
  first.receive({ type: "authenticated" });
  first.receive({ type: "subscribed", order_id: "42" });
  first.receive({
    type: "order_changed",
    order_id: "42",
    event_key: "order:42:2:OFFER",
    version: 2,
  });
  expect(notices).toHaveLength(1);
  first.serverClose(1013);
  expect(stream.connected.value).toBe(false);
  vi.advanceTimersByTime(999);
  expect(FakeSocket.instances).toHaveLength(1);
  vi.advanceTimersByTime(1);
  expect(FakeSocket.instances).toHaveLength(2);
  const second = FakeSocket.instances[1];
  second.open();
  expect(second.frames()[0]).toEqual({
    type: "authenticate",
    access_token: "token-1",
  });
  second.receive({ type: "authenticated" });
  second.receive({ type: "subscribed", order_id: "42" });
  expect(stream.connected.value).toBe(true);
  second.receive({
    type: "order_changed",
    order_id: "42",
    event_key: "order:42:2:OFFER",
    version: 2,
  });
  expect(notices).toHaveLength(1);
  // 订阅成功后重试计数重置：再次断开仍从 1 秒开始重连
  second.serverClose();
  vi.advanceTimersByTime(999);
  expect(FakeSocket.instances).toHaveLength(2);
  vi.advanceTimersByTime(1);
  expect(FakeSocket.instances).toHaveLength(3);
});

it("未成功订阅前连续断开按 1/2/4 秒递增退避", () => {
  const orderId = ref<string | undefined>("42");
  openStream(orderId);
  expect(FakeSocket.instances).toHaveLength(1);
  FakeSocket.instances[0].serverClose(1013);
  vi.advanceTimersByTime(1000);
  expect(FakeSocket.instances).toHaveLength(2);
  FakeSocket.instances[1].serverClose(1013);
  vi.advanceTimersByTime(1999);
  expect(FakeSocket.instances).toHaveLength(2);
  vi.advanceTimersByTime(1);
  expect(FakeSocket.instances).toHaveLength(3);
  FakeSocket.instances[2].serverClose(1013);
  vi.advanceTimersByTime(3999);
  expect(FakeSocket.instances).toHaveLength(3);
  vi.advanceTimersByTime(1);
  expect(FakeSocket.instances).toHaveLength(4);
});

it.each([
  [4401, "auth"],
  [4403, "forbidden"],
  [1008, "protocol"],
] as const)("关闭码 %i 停止重连并标记 %s", (code, reason) => {
  const orderId = ref<string | undefined>("42");
  const stream = openStream(orderId);
  const socket = FakeSocket.instances[0];
  socket.open();
  socket.serverClose(code);
  expect(stream.connected.value).toBe(false);
  expect(stream.blocked.value).toBe(reason);
  vi.advanceTimersByTime(60000);
  expect(FakeSocket.instances).toHaveLength(1);
});

it("切换订单关闭旧连接并订阅新订单；订单清空或作用域销毁后不再连接", () => {
  const orderId = ref<string | undefined>("42");
  openStream(orderId);
  const first = FakeSocket.instances[0];
  first.open();
  orderId.value = "43";
  expect(first.closed).toBe(1000);
  expect(FakeSocket.instances).toHaveLength(2);
  const second = FakeSocket.instances[1];
  second.open();
  second.receive({ type: "authenticated" });
  expect(second.frames()).toContainEqual({
    type: "subscribe_order",
    order_id: "43",
  });
  orderId.value = undefined;
  expect(second.closed).toBe(1000);
  vi.advanceTimersByTime(60000);
  expect(FakeSocket.instances).toHaveLength(2);
  orderId.value = "44";
  expect(FakeSocket.instances).toHaveLength(3);
  scope.stop();
  expect(FakeSocket.instances[2].closed).toBe(1000);
  vi.advanceTimersByTime(60000);
  expect(FakeSocket.instances).toHaveLength(3);
});

it("缺少浏览器 WebSocket 环境、无令牌或无订单时不发起连接", () => {
  const orderId = ref<string | undefined>("42");
  expect(defaultSocketUrl()).toBeUndefined();
  const disabled = scope.run(() =>
    useOrderStream(() => orderId.value, { token: () => "token-1" }),
  )!;
  expect(disabled.connected.value).toBe(false);
  expect(disabled.blocked.value).toBe("");
  const anonymous = scope.run(() =>
    useOrderStream(() => orderId.value, {
      token: () => null,
      url: () => URL_,
      createSocket: (url) => new FakeSocket(url),
    }),
  )!;
  expect(anonymous.connected.value).toBe(false);
  expect(FakeSocket.instances).toHaveLength(0);
});

const accepted = {
  ...sampleOrder,
  status: "ACCEPTED" as const,
  display_status: "司机已接单",
  version: 2,
};
const page = (items: { id: string; status: typeof accepted.status }[]) => ({
  items: items.map((item) => ({
    id: item.id,
    order_no: sampleOrder.order_no,
    status: item.status,
    version: 2,
    actual_fare: null,
  })),
  page: 1,
  page_size: 20,
  total: items.length,
});

it("司机履约页接入订阅组件：连上后停用轮询，事件触发刷新，断线回退轮询并重连", async () => {
  currentToken = "pass-token";
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal(
    "document",
    Object.assign(new EventTarget(), { hidden: false }),
  );
  vi.stubGlobal("location", { protocol: "http:", host: "127.0.0.1:5173" });
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.mocked(listOrders).mockResolvedValue(
    page([{ id: accepted.id, status: "ACCEPTED" }]) as never,
  );
  vi.mocked(getOrder).mockResolvedValue(accepted);
  const trip = scope.run(() => useTrip(() => "7"))!;
  await vi.advanceTimersByTimeAsync(0);
  expect(trip.order.value?.version).toBe(2);
  expect(FakeSocket.instances).toHaveLength(1);
  const socket = FakeSocket.instances[0];
  expect(socket.url).toBe("ws://127.0.0.1:5173/api/v1/ws");
  socket.open();
  expect(socket.frames()[0]).toEqual({
    type: "authenticate",
    access_token: "pass-token",
  });
  socket.receive({ type: "authenticated" });
  socket.receive({ type: "subscribed", order_id: accepted.id });
  expect(trip.streamConnected.value).toBe(true);
  socket.receive({
    type: "resync_required",
    order_id: accepted.id,
    version: 2,
  });
  await vi.advanceTimersByTimeAsync(0);
  const afterConnect = vi.mocked(getOrder).mock.calls.length;
  expect(afterConnect).toBeGreaterThanOrEqual(2);
  // 已连接：不再每 3 秒轮询（等挂起的那次轮询跑完即止）
  await vi.advanceTimersByTimeAsync(9000);
  expect(vi.mocked(getOrder).mock.calls.length).toBe(afterConnect);
  // 事件提示触发重新读取快照
  vi.mocked(getOrder).mockResolvedValueOnce({
    ...accepted,
    status: "ARRIVED",
    display_status: "司机已到达",
    version: 3,
  });
  socket.receive({
    type: "order_changed",
    order_id: accepted.id,
    event_key: "order:1:3:ARRIVE",
    event_id: "9",
    version: 3,
  });
  await vi.advanceTimersByTimeAsync(0);
  expect(trip.order.value?.status).toBe("ARRIVED");
  // 断线：回退 3 秒轮询，并按退避重连
  socket.serverClose(1013);
  await vi.advanceTimersByTimeAsync(0);
  expect(trip.streamConnected.value).toBe(false);
  const afterClose = vi.mocked(getOrder).mock.calls.length;
  await vi.advanceTimersByTimeAsync(3000);
  expect(vi.mocked(getOrder).mock.calls.length).toBeGreaterThanOrEqual(
    afterClose + 1,
  );
  expect(FakeSocket.instances.length).toBeGreaterThanOrEqual(2);
});

it("司机履约页在没有推送环境时保持原有 3 秒轮询", async () => {
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal(
    "document",
    Object.assign(new EventTarget(), { hidden: false }),
  );
  vi.mocked(listOrders).mockResolvedValue(
    page([{ id: accepted.id, status: "ACCEPTED" }]) as never,
  );
  vi.mocked(getOrder).mockResolvedValue(accepted);
  const trip = scope.run(() => useTrip(() => "7"))!;
  await vi.advanceTimersByTimeAsync(3000);
  expect(trip.streamConnected.value).toBe(false);
  expect(vi.mocked(getOrder).mock.calls.length).toBeGreaterThanOrEqual(2);
});

it("位置 15 秒过期标旧：15 秒内有效，超过 15 秒标旧，缺失或非法时间不可用", () => {
  const now = Date.parse("2027-01-02T10:00:15.000Z");
  expect(positionFreshness("2027-01-02T10:00:00.000Z", now)).toEqual({
    ageMs: 15000,
    stale: false,
  });
  expect(positionFreshness("2027-01-02T10:00:00.000Z", now + 1)).toEqual({
    ageMs: 15001,
    stale: true,
  });
  expect(positionFreshness("2027-01-02T10:00:20.000Z", now)).toEqual({
    ageMs: 0,
    stale: false,
  });
  expect(positionFreshness(null, now)).toBeNull();
  expect(positionFreshness("not-a-date", now)).toBeNull();
});

it("同一订单替换快照不重连，换单才重新订阅", () => {
  const order = ref({ id: "42", version: 1 });
  const stream = scope.run(() =>
    useOrderStream(() => order.value.id, {
      token: () => "token-1",
      url: () => URL_,
      createSocket: (url) => new FakeSocket(url),
    }),
  )!;
  const socket = FakeSocket.instances[0];
  socket.receive({ type: "subscribed", order_id: "42" });
  order.value = { id: "42", version: 2 };
  expect(stream.connected.value).toBe(true);
  expect(FakeSocket.instances).toHaveLength(1);
  order.value = { id: "43", version: 1 };
  expect(socket.closed).toBe(1000);
  expect(FakeSocket.instances).toHaveLength(2);
});
