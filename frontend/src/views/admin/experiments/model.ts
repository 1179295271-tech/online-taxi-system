import { isAxiosError } from "axios";
import type { Types } from "../../../api/http";

export type Detail = Types["ExperimentDetail"];
export type Kind = Types["ExperimentType"];
export type Status = Types["ExperimentStatus"];
export type Json = Record<string, unknown>;
export const kinds: Record<Kind, string> = {
  FULL: "综合实验",
  DISPATCH: "派单对比",
  ETA: "ETA 误差",
  ROUTING: "路径校验",
  PERFORMANCE: "派单性能",
};
export const states: Record<Status, string> = {
  CREATED: "排队中",
  RUNNING: "运行中",
  FAILED: "执行失败",
  SUCCEEDED: "执行成功",
};
export const modules = {
  dispatch: { label: kinds.DISPATCH, file: "dispatch.jsonl" },
  eta: { label: kinds.ETA, file: "eta-predictions.jsonl" },
  routing: { label: kinds.ROUTING, file: "routes.jsonl" },
  dispatch_performance: { label: kinds.PERFORMANCE, file: "performance.jsonl" },
};
export type Module = keyof typeof modules;
export const scenes = { BALANCED: "均衡", PEAK: "高峰", UNEVEN: "分布不均" };
export const segments = { PICKUP: "接驾", SERVICE: "载客" };
export const models = {
  historical: "历史均速",
  rf: "随机森林",
  served: "含回退预测",
};
export const stages = {
  snapshot: "快照与筛选",
  routing: "路网",
  prediction: "预测",
  matrix: "代价矩阵",
  solve: "求解",
  commit: "提交",
  total: "全轮",
};
export const isActive = (s: Status) => s === "CREATED" || s === "RUNNING";
const time = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});
export const stamp = (s?: string | null) =>
  s ? time.format(new Date(s)) : "—";
export function obj(value: unknown): Json {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Json)
    : {};
}
export const num = (value: unknown) =>
  typeof value === "number" && Number.isFinite(value) ? value : null;
export function fmt(value: unknown, digits = 2, suffix = "", factor = 1) {
  const n = num(value);
  return n === null ? "—" : (n * factor).toFixed(digits) + suffix;
}
export const pct = (value: unknown) => fmt(value, 2, "%", 100);
export function describe(error: unknown) {
  const detail = isAxiosError(error) ? error.response?.data?.error : undefined;
  const messages: Record<string, string> = {
    EXPERIMENT_NOT_CONFIGURED:
      "服务端尚未配置可用的实验目录，请联系管理员核对登记文件。",
    EXPERIMENT_DATASET_INVALID:
      "此版本未登记，或模型与路网不匹配。请核对数据版本。",
    EXPERIMENT_ARTIFACT_INVALID:
      "原始文件缺失或摘要不符，无法核验。请联系管理员检查产物。",
    IDEMPOTENCY_CONFLICT: "原请求与本次参数不同，请刷新实验记录后确认。",
  };
  return (
    messages[detail?.code] ||
    detail?.message ||
    "请求未完成，请检查网络后重试。"
  );
}

export function defaults() {
  return {
    type: "FULL" as Kind,
    dataset_version: "d11-seed42-v1",
    seedText: "42,43,44,45,46,47,48,49,50,51",
    size: 40,
    performance_size: 200,
    route_samples: 100,
  };
}
export function buildRequest(
  form: ReturnType<typeof defaults>,
): Types["CreateExperiment"] {
  const dataset_version = form.dataset_version.trim();
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(dataset_version))
    throw Error(
      "版本号须以字母或数字开头，仅支持字母、数字、点、下划线和连字符，最多 64 字符。",
    );
  const tokens = form.seedText.trim().split(/[,，\s]+/);
  const seeds = tokens.map(Number);
  if (
    tokens.some((t) => !/^\d+$/.test(t)) ||
    seeds.length < 10 ||
    seeds.length > 30 ||
    seeds.some((n) => n >= 2 ** 31) ||
    new Set(seeds).size !== seeds.length
  )
    throw Error("请填写 10 至 30 个不重复的整数种子，范围为 0 至 2147483647。");
  const { size, performance_size, route_samples } = form;
  const valid = (n: number, min: number, max: number) =>
    Number.isInteger(n) && n >= min && n <= max;
  if (
    !valid(size, 2, 200) ||
    !valid(performance_size, 2, 200) ||
    !valid(route_samples, 100, 1000)
  )
    throw Error(
      "派单与性能规模须为 2 至 200 的整数，路径样本须为 100 至 1000 的整数。",
    );
  return {
    type: form.type,
    dataset_version,
    config: {
      seeds,
      size,
      performance_size,
      performance_repeats: 30,
      route_samples,
    },
  };
}
