# C10 路网及仿真数据生成

任务 C10（负责人 C，前置 C01、D01、D02）。对应 FR-17、FR-31、FR-32、FR-34。数据契约沿用 D01 的 `TrajectorySample`（`backend/app/modules/intelligent/dataset.py`）；先交 60 条小样例，再用同一 CLI 扩充到 5000 条计划。

## 交付内容

| 内容 | 位置 |
| --- | --- |
| 仿真轨迹生成器与 CLI | `backend/app/modules/intelligent/simulation.py` |
| 小样例数据（60 条，seed=42） | `data/simulation/trajectories.jsonl`、`data/simulation/manifest.json` |
| 测试 | `backend/tests/test_c10_simulation.py`（4 项） |

## 生成规则

- **数据契约**：每条轨迹是 D01 `TrajectorySample`：`trajectory_id/batch_id/network_version/simulator_version/random_seed/segment_type/edge_ids/departure_at/arrived_at/actual_distance_m/actual_duration_s`。
- **路网**：读取已启用的路网（D 的 `RouteService.load`）；起终点从 `pickup_allowed` 节点里随机取可达对，路线用 `routes.shortest_path`（只走启用边）。
- **标签**：逐边累加长度；每条边实际速度 = 限速 × `uniform(0.45, 0.95)`，每个信号灯再加 `uniform(0, 45)` 秒等待；`arrived_at = departure_at + 实际耗时`。全部是合成观测（`simulator_version = sim-c10-v1`），**不使用 ETA 预测或任何模型输出作为标签**（无预测标签回流）。
- **业务段**：偶数条 `PICKUP`、奇数条 `SERVICE`，同集合内两类都有独立样本。
- **批次与划分**：按日期分批，同一批次/日期只属于一个集合。计划 5000 = **train 3500**（2027-01-02 ~ 01-08，7 天）/ **validation 750**（01-09、01-10）/ **test 750**（01-11、01-12）；`split_sizes` 按 70/15/15，`batch_plan` 把各集合数量均分到日期。最低量：train+validation ≥ 1000，test ≥ 200（`MINIMUM_REQUIRED`），5000 计划满足。
- **可复现**：每条轨迹的种子 = `(seed * 100003 + index * 7919) mod 2^31` 独立驱动 `random.Random`；相同 seed/count + 相同路网数据 → 输出字节一致；换 seed 输出不同。
- **时间**：业务时区 +08:00；出发时间在 06:00–22:00 随机。

## 运行方式

```sh
cd backend
.venv/Scripts/python.exe -m app.modules.intelligent.simulation --count 60 --seed 42 --out ../data/simulation    # 小样例（已提交）
.venv/Scripts/python.exe -m app.modules.intelligent.simulation --count 5000 --seed 42 --out ../data/simulation  # 全量扩充
```

依赖本地数据库已迁移并 seed（含 `campus-demo-v1` 路网）；脚本可从空目录复现（测试覆盖）。

## 产物

- `trajectories.jsonl`：每行一条 `TrajectorySample` JSON。
- `manifest.json`：`simulator_version`、`network_version`、`seed`、`total`、`splits`、`batches`、`plan`（5000：3500/750/750）、`minimum_required`、`parameters`（speed_factor_range、signal_wait_range_s）、`note`、`files`。

## 验证

```sh
cd backend && .venv/bin/python -m pytest tests/test_c10_simulation.py -q   # 4 passed
cd .. && python scripts/dev.py --check
```

- `test_c10_simulation.py`：批次计划（3500/750/750、最低量、批次编号唯一、`split_of_batch` 一致）；同 seed 可复现、换 seed 不同、`TrajectorySample` 校验、每个集合两类业务段都有；标签沿路网有向边首尾相连、距离=边长之和、时长≥不限速下界、`arrived_at - departure_at == actual_duration_s`；CLI 从空目录写出可复现文件。
- C10 未新增表或迁移。

## 与 D11 的交接

- D11 训练只用 train 拟合、validation 调参、test 锁定；历史统计只用训练集。
- 全量 5000 条数据不提交仓库（文件较大），按同一 CLI 可复现；消费方按 manifest 的 seed/参数复现。
- 当前 `TrajectorySample` 契约只有 `edge_ids`，不含坐标/节点；如 D11 需要额外特征字段，请反馈后再扩展（D01 契约变更需同步）。

## 待确认

- 与 D11 确认全量 5000 条数据是否需要产出为构建产物（不进仓库）以及存放位置。
- 与 D 确认是否需要按真实订单分布的起终点/时段权重（当前为均匀随机）。

评审见 [PR #21](https://github.com/1179295271-tech/online-taxi-system/pull/21)，D11 确认后把 C10 状态更新为 done。

## D11 消费记录

D11 已按本生成器扩充并消费 5000 条（3500/750/750），未覆盖仓库60条样例；数据、模型保存在本地忽略目录，通过摘要和CLI复现。无需扩展 TrajectorySample：特征从版本化路段取得，实际耗时仅作标签。评估与限制见 [D11](d11-random-forest-eta.md)。C10的分布真实性与其他消费方评审仍保留原验收流程。
