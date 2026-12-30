# D12 算法对比与实验接口

D12 提供管理员实验登记、分页列表和详情，独立 worker 消费持久化任务。`SUCCEEDED` 表示实验执行并保存产物成功，各业务指标是否达标见对应 `target_met`。三场景合成结果、独立测试误差和实际耗时如实返回，不预填目标成绩。实验查看/启动页面归 C11，本任务提供后端能力和生成的 TypeScript 类型。

## HTTP 与 C11 交接

三个接口均在 `/api/v1` 下，要求有效 ADMIN 会话，复用统一 `data/trace_id` 和错误格式。

| 方法与路径 | 输入 | 返回 |
| --- | --- | --- |
| `POST /admin/algorithm-runs` | `Idempotency-Key`；`type`、`dataset_version`、`config` | HTTP 202，仅 `run_id/status`，初始 `CREATED` |
| `GET /admin/algorithm-runs` | 可选 `type/status`；`page`、`page_size≤100` | `Page[ExperimentSummary]`，按编号倒序 |
| `GET /admin/algorithm-runs/{id}` | 编号；可选 `artifact`、`offset`、`limit≤500` | 配置、版本、指标、产物摘要、失败码及分页逐行结果 |

`type` 为 `DISPATCH/ETA/ROUTING/PERFORMANCE/FULL`。`FULL` 依次执行全部评估。默认配置为种子 42–51、每场景每策略每种子 40 单、性能输入 200×200 重复 30 次、路径 100 组；允许 10–30 个不重复整数种子、每批 2–200 单，路径 100–1000 组。performance_repeats 固定 30。

创建样例：

```json
{
  "type": "FULL",
  "dataset_version": "d11-seed42-v1",
  "config": {
    "seeds": [42, 43, 44, 45, 46, 47, 48, 49, 50, 51],
    "size": 40,
    "performance_size": 200,
    "performance_repeats": 30,
    "route_samples": 100
  }
}
```

同一管理员、同一请求键和相同内容重放原创建回执；内容改变返回 `409 IDEMPOTENCY_CONFLICT`。重放回执仍可能是 `CREATED`，页面须查询详情获取当前状态。创建只写 AlgorithmRun 和请求去重，不在 HTTP 请求中启动训练、仿真或性能测量。

列表包含 `run_id/type/status/dataset_version/created_at/started_at/ended_at`。详情另外包含：

- `config`：实际种子、批量规模、重复数。
- `versions`：路网及摘要、算法/权重/模拟器版本、模型 manifest 摘要、业务时钟、Python/平台、代码提交及源码摘要。
- `metrics.dispatch.scenarios`：三场景、两策略总体统计及每种子统计。
- `metrics.eta.segments.PICKUP/SERVICE`：RF、历史基准、回退后实际提供的预测三组 MAE/MAPE、正标签/零标签/失败数、回退数、延时分布与达标状态。
- `metrics.routing`：Dijkstra 对 Bellman-Ford 的正确率、不可达数、路网规模、延时分布。
- `metrics.dispatch_performance`：D09 完整 scan 至事务提交的 30 次测量，分列快照、路网、预测、矩阵、求解、提交和全轮耗时。
- `artifacts`：`name/sha256/bytes/rows`。默认无逐行内容，按文件名分页获取，例如 `?artifact=eta-predictions.jsonl&offset=0&limit=100`。

允许的逐行文件为 `dispatch.jsonl`、`eta-predictions.jsonl`、`routes.jsonl`、`performance.jsonl`，另保存完整 `report.json`。详情不暴露服务器绝对路径。查询逐行产物时复核摘要，缺失/损坏返回 `503 EXPERIMENT_ARTIFACT_INVALID`。待运行、运行中、执行失败时无结果需明确展示，C11 不能以零替代缺失值。

## 数据登记与运行

先按 [D11](d11-random-forest-eta.md) 生成 C10 数据并训练一次，保留完整独立划分和可信模型。已有 D11 产物可直接使用，D12 不重新训练或选参。

以下命令均在 backend 目录、项目虚拟环境执行。路径仅由部署方在命令行指定；HTTP 只接受已登记版本。

```powershell
python -m app.modules.intelligent.experiment_register --version d11-seed42-v1 --dataset ../_work/d11-data-seed42 --model-manifest ../artifacts/eta/my-version/manifest.json --model-sha256 REVIEWED_MANIFEST_SHA256 --registry ../_work/experiment-registry.json
$env:EXPERIMENT_REGISTRY = "../_work/experiment-registry.json"
python -m app.modules.intelligent.experiments --watch
```

API 进程也需设置同一个 `EXPERIMENT_REGISTRY` 后重启。登记工具检查数据最小样本数、划分、模型摘要、路网摘要和原训练 manifest 的成员对应；同名版本不能覆盖不同内容。登记后 `POST` 返回持久化任务，worker 每两秒取一项。一次运行用不带 `--watch` 的命令。worker 与 API 共用数据库和 `PRIVATE_FILE_ROOT`，产物位于该根目录的 `algorithm-runs/{run_id}`，默认已被 `.gitignore` 排除。

状态为 `CREATED → RUNNING → SUCCEEDED/FAILED`。worker 使用带旧状态条件的原子 UPDATE 抢占，不在计算期间持有业务事务；多 worker 同时抢一项只有一个执行。异常保存通用 `EXPERIMENT_EXECUTION_FAILED`，详细异常只进服务端日志。排队任务在进程重启后仍可执行。

进程被强制中断可能留下 `RUNNING`。先确认原进程已停止，再执行 `python -m app.modules.intelligent.experiments --fail-interrupted RUN_ID`，标记 `FAILED/WORKER_INTERRUPTED`；需要重跑时用新请求键登记新任务，保留旧结果，不自动重试覆盖测试产物。若操作员误标记了仍运行的任务，最终条件更新不会覆盖其 FAILED 状态。

## 比较口径

派单两策略共享 D09 的路线、候选矩阵和不可达过滤。基准按订单到达顺序逐单选择最近可行接驾距离；对照为 D09 加权匈牙利，权重保持 0.30/0.40/0.15/0.15。均衡场景司机数与订单数相同，高峰场景司机数减半且需求更集中；分布不均场景司机与需求集中在两个相距较远、双向可达的节点。

每个场景每种子重新生成同一输入，逐行记录 `input_sha256`。共同业务时钟起点为 2027-01-13 00:00 UTC，每两秒派单，接受响应 5 秒、拒绝/超时 30 秒、最终接单期限 300 秒。接单概率、路段限速扰动和信号等待按种子及订单/司机/边的固定键生成，不依赖策略的随机数调用顺序。两策略均在同一时刻到达截止时停止接受，已承诺的完整接驾/载客里程计入分母，行程可在派单观察窗口之后结束。

该仿真把司机资格、车型和位置视为已合法的教学输入，模拟有限时域内的接单行为与车辆复用，不声称是真实司机行为，也不替代 D09 提交时的并发/资格复验。接驾估计固定为每米 0.14 秒，独立的实际路段观测用限速、信号等待和扰动生成；服务器在线 RF 配置不会改变该对照。

`accept_wait_s` 从需求到司机接受；`pickup_wait_s` 再加实际接驾。两者仅统计成功接单订单，同时提供未接单比例、未匹配原因和未接单按 300 秒右删失的 `censored_wait_s`。成功率分母为所有请求。空驶率为完整承诺接驾米数/（接驾米数+载客米数），无里程返回 null。表中的等待改善率使用 accept_wait_s，成功率下降以百分点报告，目标布尔值不与任务执行成功混用。

ETA 只读 D11 原始测试成员，不拟合、不选择模型。历史速度仍来自训练集。逐样本调用可信 JSON 模型，使用样本出发时刻检查模型适用期（离线重放时钟，非绕过在线有效期）；RF 失败分别计数，并保留历史回退后的结果。MAE 使用秒差再除以 60；MAPE 只对正标签有效预测计算，零标签与失败单列。损坏/未匹配的整个数据或模型不生成伪造对比成绩，任务失败。

路径正确性在登记路网上对独立 Bellman-Ford 核对方向、边合法性、距离、同点及不可达，并测量 Dijkstra 的 P95。结果明确报告当前节点/边数；11 节点/18 边的教学结果不能宣称满足 1000 节点/5000 边的规模验收。派单性能复用 D09 私有 SQLite 基准，固定 200×200 输入重复 30 次（含事务提交，排除数据初始化与恢复），该基准独立于登记路网；线上 MySQL 与并发负载仍需另测。

## 实测与验证

[机器可读实测报告](d12-evaluation.json)记录 10 个种子、每场景每策略 40 单，累计 2400 条派单结果；D11 5000 条数据的 750 条锁定独立测试预测；100 组路径核对；200×200 重复 30 次完整派单测量。大产物与本地数据库不进 Git，报告保留每份产物摘要和实际配置。

均衡场景尚未达到等待降低 5% 的目标。高峰场景成功率改善但条件平均等待增加，不能直接解读为体验更优。RF 两业务段 MAE/MAPE 达初始阈值，MAE 仍略高于历史均速。所有数据都是教学合成结果，真实道路精度与业务收益未验收。

专项：`python -m pytest tests/test_d12_experiments.py -q`；MySQL：`python -m pytest mysql_tests -q`（仅独立 MySQL 8.4 测试库）；根目录完整：`python scripts/dev.py --check`。专项覆盖权限、枚举/分页/配置、幂等、后台任务唯一抢占、失败/中断恢复、数据版本与摘要、逐行核算、共同输入可复现、独立测试与零标签/回退统计。MySQL 增加 8 并发同键创建和 8 worker 抢占测试。本任务复用已有 AlgorithmRun 表，无新增依赖和数据库迁移。

本轮验证：后端全量 599 项通过，前端 138 项、格式/类型检查和生产构建通过；MySQL 8.4.0 独立实例 37 项并发/迁移测试通过。报告执行代码提交为 `1e086f7`，完整轮性能平均 562.615ms、P95 783.428ms、最大 789.781ms。均衡等待降低约 1.29%，分布不均降低约 16.74%；高峰接单成功率从 57% 提高至 59.5%，已接受订单平均等待从 39.55s 增至 45.35s。
