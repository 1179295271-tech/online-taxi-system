# D11 随机森林训练与版本化 ETA

D11 消费 C10 仿真轨迹和 D02 版本路网，交付训练 CLI、特征构造、可信 JSON 模型加载及统一 ETA。报价、D09 接驾派单、载客开始更新时间均可使用 RF，返回原 `EtaDTO` 的 `method=RF/model_version`，无需修改 HTTP schema。默认不启用模型；未配置或模型不可用时仍走历史均速，无有效历史依据则 `UNAVAILABLE`。

## 训练与数据隔离

`backend/app/modules/intelligent/training.py` 读取 C10 `manifest.json` 和固定文件 `trajectories.jsonl`，验证总数、分组计数、日期、批次、路网及模拟器来源。训练、验证、测试日期按时间先后排列，同批次/日期不得跨集合，轨迹 ID 重复直接拒绝；如未来同轨迹派生多个样本，应先扩展分组导出协议，不能换 ID 绕过检查。

默认要求训练+验证至少 1000 条、独立测试至少 200 条，每个集合都有 PICKUP/SERVICE。仓库现有 60 条样例只能用 `--allow-small` 验证开发流程，输出 `minimum_satisfied=false`，运行时拒绝加载它用于预测。

历史均速分别按接驾/载客从训练集的总距离/总时长拟合，零米或零秒样本不参与速度拟合。特征固定顺序为距离、出发小时、星期、工作日、高峰、路段数、信号灯数、长度加权限速、训练历史速度、业务段。距离和道路属性来自对应版本的静态路段，标签距离只校验其一致性；时间按 UTC+08:00 转换。实际耗时/到达时刻不会作为输入。首版不做学习式编码或缺失值填充；缺少边/属性、断路或非法值直接拒绝训练，在线则回退。

候选参数固定为 100 棵树，`(max_depth,min_samples_leaf)=(15,3)/(10,5)/(20,3)`，`random_state=42/n_jobs=1`。仅训练集 fit，验证集最小 MAE 选参数，平局保留前项；选定模型不再用验证集重拟合。测试集最后一次评估，分别报告两段 MAE（分钟）、正标签 MAPE、零标签、预测失败、回退数及逐行结果。已有输出版本目录不能覆盖；后续调参须另留独立测试策略，不能反复用同一测试成绩调参。

## 从空目录复现

在 backend 虚拟环境中执行。使用专门的本地训练数据库，避免修改已有联调库：

```powershell
python -m pip install -c requirements.lock -e ".[training]"
$env:APP_ENV = "test"
$env:DATABASE_URL = "sqlite:///./eta-training.local.db"
python -m alembic upgrade head
python -m app.seed
python -m app.modules.intelligent.simulation --count 5000 --seed 42 --out ../_work/d11-data-seed42
python -m app.modules.intelligent.training --dataset ../_work/d11-data-seed42 --out ../artifacts/eta/my-version --seed 42
```

计划 5000 条分为 3500 训练、750 验证、750 测试，日期批次沿用 C10。真实训练和大数据位于被忽略的 `_work/`、`artifacts/eta/`；不随 Git 提交。当前无外部共享模型地址，其他成员按上述命令复现，或由项目成员通过约定存储传递整个产物目录并校验摘要。

产物包括 `model.json`（森林数组）、`manifest.json`（特征顺序/版本、静态路网与摘要、训练统计、划分成员、候选与选定参数、种子、代码 revision/源码摘要、Python/依赖版本、适用期）、`manifest.sha256`、`report.json`、`predictions.jsonl`。同代码和依赖下相同种子可复现模型、manifest 与逐行预测；性能测量随环境变化。跨环境比较先看模型/路网/数据摘要，代码 revision 或 Python 版本不同会改变 manifest 摘要。

## 加载与回退

在 backend 的本地配置中明确设置：

```dotenv
ETA_MODEL_MANIFEST=../artifacts/eta/my-version/manifest.json
ETA_MODEL_SHA256=<审核过的manifest.sha256中的64位摘要>
```

固定读取相邻 `model.json`，不跟随 manifest 中的任意路径，不使用 pickle/joblib 反序列化。加载受文件大小、树数/节点数/深度限制，验证 manifest pin、模型与路网摘要、特征顺序、树连接、非负有限节点值。模型版本同时覆盖森林、路网、特征版本、历史统计、有效期和数据适用标记。加载缓存按路径、pin、文件修改时间区分；部署替换使用新的版本目录和新 pin。

`EtaService.from_db` 或 `from_history(...,db=db)` 取得当前静态路网摘要；仅当摘要和路网版本匹配、数据最低量满足、观测/验证结束时刻不晚于当前和出发时刻、当前及出发时刻均未过期时使用 RF。生产拒绝合成模型。损坏、缺失、非法输出、版本不匹配或过期时回退原 D02 历史依据；同点路线直接返回零。每段预计到达只由本段出发+本段时长计算，不重复累加接驾。

报价把模型版本写入 `route_quote`，`simulated` 继续表明模型/路网的合成来源。D09 保存接驾预测方法、模型版本与有效期，计算后模型配置 pin 变化或到期时不提交旧建议。服务不在运行时 fit 或调用外部模型服务。载客账单继续使用实际观测，不按 RF 预测收费。

## 已运行结果与限制

完整评估见 [D11 评估记录](d11-evaluation.json)。在 `campus-demo-v1/sim-c10-v1`、5000 条、seed=42 的合成数据上，验证选择 `100棵树/max_depth=10/min_samples_leaf=5`，每段独立测试 375 条：

| 业务段 | RF MAE 分钟 | RF MAPE | 历史 MAE 分钟 | 历史 MAPE |
| --- | ---: | ---: | ---: | ---: |
| 接驾 | 0.6081 | 12.6661% | 0.6013 | 12.5301% |
| 载客 | 0.6507 | 13.4834% | 0.6392 | 13.5556% |

两段均满足初始阈值 MAE≤3分钟/MAPE≤20%，但 RF 的 MAE 略高于历史基准，不能声称优于基准。该小型合成路网、随机速度扰动和均匀 OD 不代表真实道路分布；未据此反复调参。单次测得 JSON 森林纯推理均值约 0.233ms，不包含路网查询、首次加载、事务和完整派单耗时。

C10 样本日期是 2027-01-02 至 01-12，模型训练/验证观测截止为 2027-01-10T14:08:13Z，有效至 2027-07-09T14:08:13Z。当前业务时钟早于此截止时运行时会回退；不能为演示提前使用未来数据。测试注入对应时钟验证 RF；真实部署需要过去时刻采集的有权数据并重新训练审核。

本任务无数据库迁移、HTTP 路由或 schema 变更。专项测试覆盖分组隔离、修改测试标签不改变模型、可复现训练、JSON 导出与 sklearn 一致、损坏/无效模型回退、报价版本、载客开始与 D09 接驾指派。全量检查命令为 `python scripts/dev.py --check`，并复跑 MySQL 派单/支付/退款回归。D12 完整实验、真实路网泛化和业务指标验收保留后续任务。
