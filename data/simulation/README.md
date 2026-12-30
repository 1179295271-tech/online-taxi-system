# C10 仿真轨迹小样例

本目录是 C10 的 60 条小样例（seed=42，train 42 / validation 9 / test 9），由 `backend/app/modules/intelligent/simulation.py` 在 `campus-demo-v1` 路网上生成，仅用于联调与验证流程。全部为合成数据，不含真实出行信息，不含 ETA 预测或模型输出。

- `trajectories.jsonl`：每行一条 `TrajectorySample`。
- `manifest.json`：批次划分、计划（5000 = 3500/750/750）、最低量、仿真参数与 seed。

重新生成（仓库根目录只需执行 backend 一条，依赖本地数据库已迁移并 seed）：

```sh
cd backend
python -m app.modules.intelligent.simulation --count 60 --seed 42 --out ../data/simulation
python -m app.modules.intelligent.simulation --count 5000 --seed 42 --out ../data/simulation
```

全量 5000 条按同一命令可复现，不提交仓库。详见 `docs/development/c10-simulation.md`。
