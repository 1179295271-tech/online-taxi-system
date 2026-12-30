import { afterEach, expect, it, vi } from "vitest";
import { effectScope } from "vue";
import { get, post } from "../../../api/http";
import { getRun } from "../../../api/experiments";
import { buildRequest, defaults, fmt, pct, stamp, type Detail } from "./model";
import { useRuns, useSubmission } from "./useRuns";
import { verify } from "./verify";

vi.mock("../../../api/http", () => ({ get: vi.fn(), post: vi.fn() }));
const url = "/admin/algorithm-runs";
const read = vi.mocked(get),
  write = vi.mocked(post);
afterEach(() => {
  vi.resetAllMocks();
  vi.useRealTimers();
});

it("builds the D12 command with distinct seeds and a fixed thirty rounds", () => {
  const input = {
    ...defaults(),
    seedText: "0，2,3 4,5,6,7,8,9,2147483647",
    dataset_version: "  demo.1 ",
  };
  expect(buildRequest(input)).toEqual({
    type: "FULL",
    dataset_version: "demo.1",
    config: {
      seeds: [0, 2, 3, 4, 5, 6, 7, 8, 9, 2147483647],
      size: 40,
      performance_size: 200,
      performance_repeats: 30,
      route_samples: 100,
    },
  });
});
it.each([
  { size: 1 },
  { size: 200.1 },
  { performance_size: 201 },
  { route_samples: 99 },
  { route_samples: 1001 },
  { dataset_version: "../bad" },
  { seedText: "1,2" },
  { seedText: defaults().seedText + ",42" },
  { seedText: defaults().seedText + ",2147483648" },
  { seedText: Array.from({ length: 31 }, (_, i) => i).join(",") },
])("rejects invalid input %o", (patch) => {
  expect(() => buildRequest({ ...defaults(), ...patch })).toThrow();
});
it("preserves missing metrics, negative improvement and China Standard Time", () => {
  expect(fmt(null)).toBe("—");
  expect(fmt(0)).toBe("0.00");
  expect(pct(-0.1466)).toBe("-14.66%");
  expect(stamp("2026-01-01T16:00:00Z")).toContain("02 00:00:00");
});
function storage() {
  const map = new Map<string, string>();
  return {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => map.set(key, value),
    removeItem: (key: string) => map.delete(key),
  };
}
it("deduplicates clicks and replays exactly the uncertain request for the same admin after reload", async () => {
  const session = storage();
  const command = buildRequest(defaults());
  const a = useSubmission("1", session);
  write
    .mockRejectedValueOnce(new Error("lost 202"))
    .mockResolvedValueOnce({ run_id: "29", status: "CREATED" });
  await Promise.all([a.submit(command), a.submit(command)]);
  expect(write).toHaveBeenCalledTimes(1);
  expect(useSubmission("2", session).pending.value).toBeUndefined();
  const retry = useSubmission("1", session);
  expect(retry.pending.value?.key).toBeTruthy();
  expect(await retry.submit({ ...command, type: "ETA" })).toBe("29");
  expect(write.mock.calls[1]).toEqual([url, command, write.mock.calls[0][2]]);
  expect(useSubmission("1", session).pending.value).toBeUndefined();
});
it.each([
  [422, "EXPERIMENT_DATASET_INVALID"],
  [503, "EXPERIMENT_NOT_CONFIGURED"],
])("unlocks the form on explicit rejection %i", async (status, code) => {
  const a = useSubmission("3", storage());
  write.mockRejectedValueOnce({
    isAxiosError: true,
    response: { status, data: { error: { code } } },
  });
  await a.submit(buildRequest(defaults()));
  expect(a.pending.value).toBeUndefined();
  expect(a.error.value).toContain("登记");
  expect(a.busy.value).toBe(false);
});
it("pins raw queries to the selected run, artifact and offset", async () => {
  const params = { artifact: "dispatch.jsonl", offset: 500, limit: 500 };
  await getRun("41", params);
  expect(read).toHaveBeenCalledWith(url + "/41", params);
});
it("loads filtered pages and ignores a delayed response after changing filters", async () => {
  const scope = effectScope(),
    state = scope.run(() => useRuns())!;
  let finish!: (value: unknown) => void;
  read
    .mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    )
    .mockResolvedValueOnce({ items: [], total: 0, page: 1 });
  const first = state.load(2);
  state.status.value = "FAILED";
  state.kind.value = "ETA";
  await state.load();
  finish({ items: [{ run_id: "9", status: "SUCCEEDED" }] });
  await first;
  expect(read).toHaveBeenLastCalledWith(url, {
    page: 1,
    page_size: 8,
    type: "ETA",
    status: "FAILED",
  });
  expect(state.history.value?.items).toEqual([]);
  expect(state.active.value).toBe("");
  scope.stop();
});
it.each(["FAILED", "SUCCEEDED"])(
  "follows the receipt even if not on page one, stops on %s",
  async (status) => {
    vi.useFakeTimers();
    const scope = effectScope(),
      state = scope.run(() => useRuns())!;
    read
      .mockResolvedValueOnce({ items: [] })
      .mockResolvedValueOnce({ run_id: "12", status: "RUNNING" })
      .mockResolvedValueOnce({ run_id: "12", status });
    state.created("12");
    await vi.advanceTimersByTimeAsync(2999);
    expect(read).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(1);
    expect(state.run.value?.status).toBe(status);
    await vi.advanceTimersByTimeAsync(6000);
    expect(read).toHaveBeenCalledTimes(3);
    expect(read).toHaveBeenLastCalledWith(url + "/12", undefined);
    scope.stop();
  },
);
it("does not display stale details, overlap slow polls, or continue polling after unmount", async () => {
  vi.useFakeTimers();
  const scope = effectScope(),
    state = scope.run(() => useRuns())!;
  let finish!: (value: unknown) => void;
  read
    .mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    )
    .mockResolvedValueOnce({ run_id: "2", status: "RUNNING" })
    .mockReturnValueOnce(new Promise(() => {}));
  const old = state.select("1");
  await state.select("2");
  finish({ run_id: "1", status: "FAILED" });
  await old;
  expect(state.run.value?.run_id).toBe("2");
  await vi.advanceTimersByTimeAsync(9000);
  expect(read).toHaveBeenCalledTimes(3);
  scope.stop();
  await vi.advanceTimersByTimeAsync(9000);
  expect(read).toHaveBeenCalledTimes(3);
});
function report(data: {
  config?: Partial<Detail["config"]>;
  versions?: Detail["versions"];
  metrics?: Detail["metrics"];
}): Detail {
  return {
    run_id: "7",
    type: "FULL",
    status: "SUCCEEDED",
    dataset_version: "demo",
    created_at: "2026-01-01T00:00:00Z",
    started_at: null,
    ended_at: null,
    artifacts: [],
    offset: 0,
    total_rows: 0,
    failure_code: null,
    versions: {},
    metrics: null,
    ...data,
    config: {
      size: 40,
      performance_size: 200,
      performance_repeats: 30,
      route_samples: 100,
      ...data.config,
    },
  };
}

it("detects a mismatched reference distance even when the reported pass flag is true", () => {
  const run = report({
    config: { route_samples: 2 },
    metrics: {
      routing: {
        count: 2,
        correct_count: 2,
        unreachable_count: 1,
        latency_ms: { mean: 2, p50: 1, p95: 3, max: 3 },
        target_met: true,
      },
    },
  });
  const rows = [
    {
      correct: true,
      reachable: true,
      distance_m: 31,
      reference_distance_m: 31,
      latency_ms: 1,
    },
    {
      correct: true,
      reachable: false,
      distance_m: null,
      reference_distance_m: null,
      latency_ms: 3,
    },
  ];
  expect(verify(run, "routing", rows).differences).toEqual([]);
  rows[0].distance_m = 31.0009;
  expect(verify(run, "routing", rows).differences).toEqual([]);
  rows[0].distance_m = 32;
  expect(verify(run, "routing", rows).differences[0]).toContain("参考距离");
  expect(() => verify(run, "routing", [])).toThrow("没有原始记录");
});
it("uses positive labels only for MAPE, includes zeros for MAE, and counts missing RF predictions", () => {
  const base = {
    count: 2,
    predicted_count: 2,
    positive_label_count: 1,
    zero_label_count: 1,
    failure_count: 0,
    mae_minutes: 0.5,
    mape_percent: 0,
  };
  const stats = {
    historical: base,
    served: base,
    rf: { ...base, predicted_count: 1, failure_count: 1, mae_minutes: 0 },
    fallback_count: 1,
    latency_ms: { p95: 1 },
    target_met: false,
  };
  const run = report({
    metrics: {
      eta: { test_count: 4, segments: { PICKUP: stats, SERVICE: stats } },
    },
  });
  const rows = ["PICKUP", "SERVICE"].flatMap((segment_type) =>
    [0, 60].map((actual) => ({
      segment_type,
      actual_duration_s: actual,
      historical_duration_s: 60,
      served_duration_s: 60,
      rf_duration_s: actual || null,
      fallback: !actual,
      prediction_ms: 1,
    })),
  );
  expect(verify(run, "eta", rows).differences).toEqual([]);
  rows[1].rf_duration_s = 90;
  expect(verify(run, "eta", rows).differences.join()).toContain("mape_percent");
});
it("requires both dispatch strategies to use identical inputs", () => {
  const run = report({
    config: { seeds: [42], size: 1 },
    versions: { baseline_algorithm: "a", dispatch_algorithm: "b" },
  });
  const row = {
    scenario: "BALANCED",
    seed: 42,
    order_id: "1",
    accepted: false,
    service_m: 0,
    pickup_m: 0,
  };
  expect(() =>
    verify(run, "dispatch", [
      { ...row, strategy: "a", input_sha256: "1" },
      { ...row, strategy: "b", input_sha256: "2" },
    ]),
  ).toThrow("相同输入");
});
it("rejects performance rounds with an unrelated matching digest", () => {
  const run = report({
    config: { performance_repeats: 30 },
    metrics: { dispatch_performance: { matching_sha256: "expected" } },
  });
  expect(() =>
    verify(run, "dispatch_performance", [
      { round: 1, matching_sha256: "other" },
    ]),
  ).toThrow("匹配摘要");
});
