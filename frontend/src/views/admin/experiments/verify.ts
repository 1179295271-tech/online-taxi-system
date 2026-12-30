import {
  type Json,
  type Detail,
  type Module,
  models,
  obj,
  num,
  segments,
  scenes,
  stages,
} from "./model";

function number(x: unknown) {
  const n = num(x);
  if (n === null || n < 0) throw Error("原始记录中缺少有效的数值。");
  return n;
}
function count(rows: Json[], key: string) {
  if (rows.some((r) => typeof r[key] !== "boolean"))
    throw Error("原始记录中缺少 " + key + " 标记。");
  return rows.filter((r) => r[key]).length;
}
const sum = (a: number[]) => a.reduce((s, n) => s + n, 0);
const mean = (a: number[]) => (a.length ? sum(a) / a.length : null);
function percentile(a: number[], fraction = 0.95) {
  return a.length
    ? [...a].sort((x, y) => x - y)[Math.ceil(a.length * fraction) - 1]
    : null;
}

// Recompute from D12 JSONL, never from rendered/rounded values. No live orders are used.
export function verify(run: Detail, section: Module, rows: Json[]) {
  const metric = obj(run.metrics?.[section]);
  const differences: string[] = [];
  let checked = 0;
  const check = (
    label: string,
    stored: unknown,
    actual: number | null | boolean,
    tolerance = 1e-7,
  ) => {
    checked++;
    if (
      stored === actual ||
      (typeof actual === "number" &&
        typeof stored === "number" &&
        Math.abs(stored - actual) <= tolerance)
    )
      return;
    differences.push(
      label +
        "（报告 " +
        String(stored ?? "—") +
        "，复算 " +
        String(actual ?? "—") +
        "）",
    );
  };
  if (!rows.length) throw Error("没有原始记录，无法核验。");
  if (section === "dispatch") {
    const ids = [
      run.versions.baseline_algorithm,
      run.versions.dispatch_algorithm,
    ];
    const seeds = run.config.seeds ?? [];
    if (
      !seeds.length ||
      ids.some((s) => typeof s !== "string") ||
      ids[0] === ids[1]
    )
      throw Error("缺少派单算法版本或随机种子。");
    check(
      "记录总数",
      rows.length,
      Object.keys(scenes).length * ids.length * seeds.length * run.config.size,
    );
    for (const [scenario, name] of Object.entries(scenes)) {
      const scene = obj(obj(metric.scenarios)[scenario]);
      const inputs = new Map<string, unknown>();
      const [before, after] = ids.map((id, index) => {
        const stats = obj(obj(scene.strategies)[String(id)]);
        const sample = rows.filter(
          (r) => r.scenario === scenario && r.strategy === id,
        );
        const label = name + (index ? " 匈牙利" : " 贪心");
        const accepted = count(sample, "accepted");
        const waits = sample
          .filter((r) => r.accepted)
          .map((r) => number(r.accept_wait_s));
        const distance = sum(sample.map((r) => number(r.pickup_m)));
        const total = distance + sum(sample.map((r) => number(r.service_m)));
        const success = sample.length ? accepted / sample.length : null;
        const wait = mean(waits);
        const keys = new Set<string>();
        const perSeed = new Map<number, number>();
        for (const row of sample) {
          const seed = number(row.seed);
          const key = seed + "." + String(row.order_id);
          if (
            !seeds.includes(seed) ||
            !row.order_id ||
            keys.has(key) ||
            !row.input_sha256
          )
            throw Error(label + " 的种子、订单或输入摘要无效。");
          keys.add(key);
          perSeed.set(seed, (perSeed.get(seed) ?? 0) + 1);
          if (index === 0) inputs.set(key, row.input_sha256);
          else if (inputs.get(key) !== row.input_sha256)
            throw Error(name + " 的两种策略未使用相同输入。");
        }
        if (seeds.some((seed) => perSeed.get(seed) !== run.config.size))
          throw Error(label + " 的每种子样本量与配置不符。");
        check(label + " 样本量", sample.length, seeds.length * run.config.size);
        check(label + " 请求数", stats.orders, sample.length);
        check(label + " 接单数", stats.accepted, accepted);
        check(label + " 成功率", stats.success_rate, success);
        check(
          label + " 未接单率",
          stats.unaccepted_fraction,
          success === null ? null : 1 - success,
        );
        check(label + " 平均等待", obj(stats.accept_wait_s).mean, wait);
        check(label + " P95", obj(stats.accept_wait_s).p95, percentile(waits));
        check(
          label + " 接驾等待",
          obj(stats.pickup_wait_s).mean,
          mean(
            sample
              .filter((r) => r.accepted)
              .map((r) => number(r.pickup_wait_s)),
          ),
        );
        check(
          label + " 空驶率",
          stats.empty_mileage_ratio,
          total ? distance / total : null,
        );
        return { wait, success };
      });
      const delta =
        before.wait && after.wait !== null
          ? (before.wait - after.wait) / before.wait
          : null;
      const drop =
        before.success !== null && after.success !== null
          ? before.success - after.success
          : null;
      check(name + " 等待降低率", scene.wait_reduction_fraction, delta);
      check(
        name + " 成功率下降",
        scene.success_rate_drop_pp,
        drop === null ? null : drop * 100,
      );
      check(
        name + " 达标",
        scene.target_met,
        delta !== null && delta >= 0.05 && drop !== null && drop <= 0.02,
      );
    }
  } else if (section === "eta") {
    check("测试集", metric.test_count, rows.length);
    check(
      "业务段",
      rows.length,
      rows.filter(
        (r) => r.segment_type === "SERVICE" || r.segment_type === "PICKUP",
      ).length,
    );
    for (const [key, name] of Object.entries(segments)) {
      const data = obj(obj(metric.segments)[key]);
      const sample = rows.filter((r) => r.segment_type === key);
      check(name + " 回退次数", data.fallback_count, count(sample, "fallback"));
      check(
        name + " 耗时 P95",
        obj(data.latency_ms).p95,
        percentile(sample.map((r) => number(r.prediction_ms))),
      );
      for (const [method, label] of Object.entries(models)) {
        const group = obj(data[method]);
        const errors: number[] = [],
          ratios: number[] = [];
        for (const r of sample) {
          const actual = number(r.actual_duration_s),
            predicted = r[method + "_duration_s"];
          if (predicted === null) continue;
          const diff = Math.abs(actual - number(predicted));
          errors.push(diff / 60);
          if (actual > 0) ratios.push((diff / actual) * 100);
        }
        const mae = mean(errors),
          mape = mean(ratios);
        const results: Json = {
          count: sample.length,
          predicted_count: errors.length,
          positive_label_count: ratios.length,
          zero_label_count: sample.filter((r) => r.actual_duration_s === 0)
            .length,
          failure_count: sample.length - errors.length,
          mae_minutes: mae,
          mape_percent: mape,
        };
        for (const k of Object.keys(results))
          check(
            name + " " + label + " " + k,
            group[k],
            results[k] as number | null,
          );
        if (method === "rf")
          check(
            name + " 达标",
            data.target_met,
            errors.length === sample.length &&
              mae !== null &&
              mae <= 3 &&
              mape !== null &&
              mape <= 20,
          );
      }
    }
  } else if (section === "routing") {
    const correct = count(rows, "correct"),
      latency = rows.map((r) => number(r.latency_ms));
    check("路径样本数", metric.count, rows.length);
    check("配置样本数", run.config.route_samples, rows.length);
    check("正确数", metric.correct_count, correct);
    check(
      "不可达数",
      metric.unreachable_count,
      rows.length - count(rows, "reachable"),
    );
    check(
      "参考距离",
      rows.filter(
        (r) =>
          r.correct &&
          (r.reachable
            ? Math.abs(number(r.distance_m) - number(r.reference_distance_m)) >=
              0.001
            : r.distance_m !== null || r.reference_distance_m !== null),
      ).length,
      0,
    );
    check("平均耗时", obj(metric.latency_ms).mean, mean(latency));
    check("耗时 P50", obj(metric.latency_ms).p50, percentile(latency, 0.5));
    const tail = percentile(latency);
    check("耗时 P95", obj(metric.latency_ms).p95, tail);
    check("最大耗时", obj(metric.latency_ms).max, Math.max(...latency));
    check(
      "达标",
      metric.target_met,
      correct === rows.length && tail !== null && tail <= 1000,
    );
  } else {
    check("实验规模", metric.size, run.config.performance_size);
    check("轮数", metric.repeats, rows.length);
    check("配置轮数", run.config.performance_repeats, rows.length);
    const totals = Array.isArray(metric.totals_ms) ? metric.totals_ms : [];
    check("全轮耗时数量", totals.length, rows.length);
    rows.forEach((row, i) => {
      if (
        !row.matching_sha256 ||
        row.matching_sha256 !== metric.matching_sha256 ||
        row.round !== i + 1
      )
        throw Error("第 " + (i + 1) + " 轮编号或匹配摘要不符。");
      check(
        "第 " + (i + 1) + " 轮",
        totals[i],
        number(obj(row.milliseconds).total),
        0.000501,
      );
    });
    for (const [stage, label] of Object.entries(stages)) {
      const values = rows.map((r) => number(obj(r.milliseconds)[stage]));
      const group = obj(obj(metric.milliseconds)[stage]);
      // D12 saves full-precision per-round times, and reports rounded milliseconds.
      check(label + " 平均耗时", group.avg, mean(values), 0.000501);
      check(label + " P95", group.p95, percentile(values), 0.000501);
      check(label + " 最大耗时", group.max, Math.max(...values), 0.000501);
      if (stage === "total")
        check("达标", metric.target_met, number(group.max) <= 2000);
    }
  }
  return { checked, differences };
}
