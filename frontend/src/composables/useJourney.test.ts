import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope } from "vue";
import { cityApi } from "../api/city";
import { useJourney } from "./useJourney";
import { sampleOrder } from "../views/passenger/fixtures";
import type { Types } from "../api/http";
vi.mock("../api/city", () => ({
  cityApi: { journey: vi.fn(), journeyStep: vi.fn() },
}));
let scope = effectScope();
const snapshot = (revision = 0): Types["JourneyDTO"] => ({
  order: { ...sampleOrder, status: "ACCEPTED" },
  revision,
  phase: null,
  route: null,
  travelled_path: [],
  travelled_m: 0,
  target_m: 0,
  total_m: 0,
  moving: false,
  updated_at: null,
  simulated: true,
  speed_m_s: 12,
  message: "准备接驾",
});
const storage = new Map<string, string>();
beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  storage.clear();
  scope = effectScope();
  vi.stubGlobal(
    "document",
    Object.assign(new EventTarget(), { hidden: false }),
  );
  vi.stubGlobal("sessionStorage", {
    getItem: (key: string) => storage.get(key) ?? null,
    setItem: (key: string, value: string) => storage.set(key, value),
    removeItem: (key: string) => storage.delete(key),
  });
  vi.mocked(cityApi.journey).mockResolvedValue(snapshot());
});
afterEach(() => {
  scope.stop();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
const setup = () =>
  scope.run(() =>
    useJourney(
      () => "scene",
      () => sampleOrder.id,
    ),
  )!;
it("刷新后恢复未决步骤，重试使用原请求和原键", async () => {
  const saved = {
    body: {
      action: "START",
      order_id: sampleOrder.id,
      expected_version: 3,
      expected_revision: 4,
    },
    key: "original-key",
  };
  storage.set(`demo-step:scene:${sampleOrder.id}`, JSON.stringify(saved));
  const state = setup();
  await vi.advanceTimersByTimeAsync(0);
  vi.mocked(cityApi.journeyStep).mockResolvedValue(snapshot(5));
  await state.send("START");
  expect(cityApi.journeyStep).toHaveBeenCalledWith(
    "scene",
    saved.body,
    "original-key",
  );
  expect(state.pending.value).toBeUndefined();
  expect(storage.size).toBe(0);
});
it("双击只执行一次，断网后新按钮也只能重试原步骤", async () => {
  const state = setup();
  await vi.advanceTimersByTimeAsync(0);
  let reject!: (value: unknown) => void;
  vi.mocked(cityApi.journeyStep).mockReturnValueOnce(
    new Promise((_, r) => {
      reject = r;
    }),
  );
  const first = state.send("MOVE");
  await state.send("MOVE");
  expect(cityApi.journeyStep).toHaveBeenCalledTimes(1);
  reject(new Error("offline"));
  await first;
  const initial = vi.mocked(cityApi.journeyStep).mock.calls[0];
  vi.mocked(cityApi.journeyStep).mockResolvedValue(snapshot(1));
  await state.send("END");
  expect(vi.mocked(cityApi.journeyStep).mock.calls[1]).toEqual(initial);
});
it("状态冲突清除未决步骤并保留错误说明", async () => {
  const state = setup();
  await vi.advanceTimersByTimeAsync(0);
  vi.mocked(cityApi.journeyStep).mockRejectedValue({
    response: {
      status: 409,
      data: { error: { code: "STATE_CONFLICT", message: "车辆尚未到达" } },
    },
  });
  await state.send("ARRIVE");
  await vi.advanceTimersByTimeAsync(0);
  expect(state.pending.value).toBeUndefined();
  expect(state.error.value).toContain("尚未到达");
});
it("操作前发出的迟到查询不能覆盖操作结果", async () => {
  const state = setup();
  await vi.advanceTimersByTimeAsync(0);
  let finish!: (value: Types["JourneyDTO"]) => void;
  vi.mocked(cityApi.journey).mockReturnValueOnce(
    new Promise((r) => {
      finish = r;
    }),
  );
  const stale = state.load();
  vi.mocked(cityApi.journeyStep).mockResolvedValue(snapshot(2));
  await state.send("PREPARE");
  finish(snapshot(0));
  await stale;
  expect(state.data.value?.revision).toBe(2);
});
