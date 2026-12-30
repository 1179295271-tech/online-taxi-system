# D90 核心并发与算法验收

D90 从最新集成分支验证订单、预约、支付、优惠、退款、事件与模型回退，不替代 A90/B90/C90 的最终跨角色发布验收。D12 与 C11 已合入的基线为 `bf81a2a`。本任务新增测试与测量工具，不增加接口、依赖或数据库迁移。

## 交付与验收状态

- [AC-01 至 AC-16 证据映射](d90-cases.json)：明确自动化验证范围和待人工/供应商验收内容。
- [机器可读本轮报告](d90-evidence.json)：由真实 JUnit、前端测试结果、D90 性能与完整 D12 实验生成，记录每项实际通过的测试、耗时、版本和输入摘要。
- `backend/mysql_tests/test_d90_acceptance.py`：补充预约取消与触发的真实锁竞争，以及完整优惠下单、履约、支付失败、新键重试、错误金额通知、50 并发成功回调、20 并发退款后的账务一致性。
- `backend/tests/test_d90_clock.py`：固定 08:00 接驾 6 分钟、08:06 上车、载客 28 分钟、08:34 到达，不重复累计接驾。
- `backend/tests/test_d90_runtime.py`：真实 API、A06 WebSocket、发布 worker 和定时扫描 worker 的本机小样本端到端测量。
- `intelligent.acceptance_benchmark`：1000 节点/5000 有向边下 100 组 Dijkstra 路径与独立 Bellman-Ford 核对，以及 200×200 输入 30 轮完整派单，保留每组/轮原始记录。
- `scripts/d90_acceptance.py`：以证据生成验收报告，缺失/失败/跳过测试都不能计为通过。汇总始终保留 `release_ready=false` 及发布阻塞项，不能将执行成功当成业务指标全达标。

复用既有 MySQL 测试：50 司机抢单、单司机两单、取消接单竞争、50 个同键建单/支付、预约50个 worker 重入、指派超时竞态、优惠最后名额、50 回调核销、退款恢复、8 worker 唯一实验抢占。本轮新增用完整真实业务命令构造优惠流水，不直接插入“已支付”业务结果。退款用独立负收入冲正，原支付、收入和优惠核销记录保留；未擅自返券。

## 自动化证据与发布条件分开

AC-03/04/05/15/16 的后端与 MySQL 核心断言通过后可视为本任务工程范围已验证；其他 AC 的后端证据同时交给 A/B/C 复核。AC-10 的均衡等待降低 5% 目标未达到；AC-11 的 RF MAE 略高于历史基准。数据仍是教学合成路网/仿真，不证明真实道路泛化能力。报告保留这些事实，不通过调换测试集或预填成绩使其“达标”。

真实短信、真实支付、地图服务、浏览器拒绝定位/下载/多端全流程，以及人工权限与报表交叉复核仍由相应负责人完成。全组未完成前，D90 功能 PR 面向 `dev`；不把本轮报告标为正式发布通过，不自动合并到 `main`。最终发布 PR 在全组核验后按 [Git 流程](git-workflow.md) 从 `dev` 发起。

## 测量边界

| 项目 | 实际测量 | 不应据此推断 |
| --- | --- | --- |
| 路径 | 1000 原创合成节点、5000 有向边、固定种子42、100组含同点查询；完整 Dijkstra、路径重建和 DTO；每组与 Bellman-Ford 独立核对 | 数据库加载、地图供应商网络、真实大城市路网性能 |
| 完整派单 | D09 私有 SQLite、200单×200司机、同快照恢复30轮，分列快照/路线/预测/矩阵/求解/事务提交 | MySQL 线上完整轮延时、正式并发负载；MySQL正确性另由竞态测试验证 |
| 状态可见性 | 10次接受/取消：HTTP命令开始→独立watch发布进程→A06 WebSocket收到版本→权威GET；实际sleep扫描 | 真实浏览器渲染时间、正式并发下95%服务等级保证 |
| 预约触发 | 5次真实预约创建、压缩等待至派单触发点，独立 `--scan-orders --watch`；每50ms观察数据库，包含观察误差 | 提前15分钟等待的完整现场演示、线上并发调度性能 |
| ETA | D11锁定训练3500/验证750/测试750、相同模型和历史速度，D12只重放750条独立测试段 | 对同一测试集重新调参；真实道路效果 |

第一轮独立测量：100组路径全部正确，P95约10.7ms；30轮完整派单最大约469ms。10次状态可见性P95约2.07s，5次预约触发P95约1.35s。最终提交版本的实测数据以机器报告为准，统计采用排序向上取整的分位秩。小样本只作为回归证据。

## 复现

先安装仓库锁定依赖。所有测试使用隔离库，保留已有本地演示数据库及 `_work/outputs`。

在仓库根目录 PowerShell 运行标准全量检查，同时导出真实证据：

```powershell
$evidenceRoot = Join-Path $PWD "outputs/d90"
New-Item -ItemType Directory -Force $evidenceRoot | Out-Null
$env:D90_EVIDENCE_DIR = $evidenceRoot
$env:PYTEST_ADDOPTS = "--junitxml=`"$evidenceRoot/backend.xml`""
.\backend\.venv\Scripts\python.exe scripts/dev.py --check
Remove-Item Env:PYTEST_ADDOPTS
pnpm --dir frontend exec vitest run --reporter=json --outputFile="$evidenceRoot/frontend.json"
```

Linux 对应使用 `backend/.venv/bin/python` 和 `export` 环境变量。标准全量包含新增时钟、证据映射、规模生成及本机进程回归；CI另外实际执行1000/5000规模测量，不在一般单元测试中将机器耗时当作确定常量。

MySQL 8.4 仅在独立可销毁测试库执行，`DATABASE_URL` 必须明确指向该库，测试会新增业务样例并清理测试业务记录。不要指向用户演示库/共享库：

```powershell
Set-Location backend
$env:APP_ENV = "test"
$env:DATABASE_URL = "mysql+pymysql://TEST_USER:TEST_PASSWORD@127.0.0.1:TEST_PORT/ride_d90?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest mysql_tests -q --junitxml=../outputs/d90/mysql.xml
.\.venv\Scripts\python.exe -m alembic downgrade d060001
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m alembic downgrade dde49d9e1056
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
```

在 backend 执行性能测量；每次输出使用新文件名以保留历史：

```powershell
.\.venv\Scripts\python.exe -m app.modules.intelligent.acceptance_benchmark --out ../outputs/d90/performance.json
```

完整 D12 实验使用独立演示数据库和已审核模型摘要，按 [D12 登记与 worker 说明](d12-algorithm-experiments.md)运行 FULL，通过详情接口把结果保存为 `outputs/d90/experiment.json`。不得重训以改善本轮测试成绩。C11 可从相同产物核对页面统计。

收集已存在的实际结果：

```powershell
.\backend\.venv\Scripts\python.exe scripts/d90_acceptance.py --backend outputs/d90/backend.xml --mysql outputs/d90/mysql.xml --benchmark outputs/d90/performance.json --experiment outputs/d90/experiment.json --runtime-dir outputs/d90 --frontend outputs/d90/frontend.json --out outputs/d90/evidence.json
```

汇总会核对AC映射的每项测试，任一实际失败、跳过、缺失或性能阈值未通过都返回失败状态。源文件摘要记录在报告中，未经核验的日志不能作为已验收结果。XML和大产物保留本机，提交的报告不含令牌、数据库连接串、原始账户数据和私有路径。

## 本轮最终记录

代码提交 `649f3f4`，标准全量后端615项、前端163项、MySQL 8.4.0独立库39项全部通过，无跳过；格式/类型/生产构建、pip check及OpenAPI/D01/C01类型同步通过。MySQL完成d060001与dde49d9e1056两轮downgrade/upgrade/check。

| 测量 | 本轮结果 |
| --- | --- |
| 1000节点/5000边路径 | 100/100正确，P95 7.393ms，最大8.920ms |
| 200×200完整派单30轮 | 平均436.676ms，P95 582.567ms，最大621.607ms |
| 10次本机状态可见性 | P95 2.065s |
| 5次本机预约触发 | P95 1.350s |

隔离库重新执行FULL（2400派单行、750独立ETA、100路径、30性能轮）；与D12已提交报告相比，配置、模型版本、三场景派单全部指标及派单文件SHA-256完全一致，PICKUP/SERVICE的RF/历史/回退统计也相同，环境与耗时单列。C11所消费的相同后端数据已由D复核，不能替代C90的页面人工验收。均衡等待仍仅降低1.29%，高峰条件平均等待增加，分布不均降低16.74%；两段RF的MAE仍略高于历史基准。本任务保留这些未达目标事实。
