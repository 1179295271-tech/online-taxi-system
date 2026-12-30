# C11 实验结果页面与报表核验

管理员登录后从首页进入“算法实验”，也可直接访问 `/admin/algorithm-runs`。本次交付对应 FR-27、FR-31、FR-34，依赖 [C09 监控与运营报表](c09-admin-monitor-reports.md) 和 [D12 实验服务](d12-algorithm-experiments.md)。

## 怎样看一项实验

1. 选“新建实验”，填写已登记的数据集版本，选择综合实验或单项实验。默认版本 `d11-seed42-v1` 需要在本机登记。页面只提交版本名和实验参数。类型、状态可分别筛选，每页显示 8 条记录。
2. 收到 HTTP 202 后，页面用回执中的编号读取详情。排队或运行中的任务每 3 秒刷新，离开页面不影响后台执行。若登记结果未知，在同一浏览器标签页选择“确认提交结果”，原请求键和参数会一同重放。失败记录显示错误码，修复原因后另建实验。
3. 展开“配置、版本与产物”，核对种子、批量、路网、权重、模型、运行环境、代码提交与文件 SHA-256。执行成功只表示产物已保存。各指标旁的达标标记取自该次实验，缺值显示为“—”。
4. 切换图表和对比指标。“查看原始记录”每页 10 行，“核验统计”按需每页最多读取 500 行并复算当前分类。可停止核验。文件缺失、摘要变化或行数不符会中止核验，数值差异逐项列出。页面还能展开该分类原始指标 JSON。

运营报表沿用 C09 的业务数据和筛选条件。实验页只查询 D12 的离线记录，模拟请求、预测样本和基准测量均不计入运营报表。两页通过链接互相访问。

## 接口和权限

D12 在 `/api/v1` 下校验 ADMIN 会话，路由守卫同时限制页面入口。未登录跳至登录页，乘客及司机回到各自首页。没有新增 HTTP 字段、数据库迁移或依赖。

| 请求 | 客户端处理 |
| --- | --- |
| `POST /admin/algorithm-runs` | 携带 Idempotency-Key，202 只读 run_id 和 status。重放时再次按编号读取实际进度。 |
| `GET /admin/algorithm-runs` | 使用 type、status、page、page_size。筛选切换后忽略旧响应。 |
| `GET /admin/algorithm-runs/{id}` | 默认取详情。按 artifact、offset、limit 取原始记录。服务端校验文件摘要，前端核对编号、文件名、摘要、偏移量和行数。 |

## Windows 本机复现

已有 D12 演示环境时，沿用该环境的数据库、私有目录和登记文件，启动 API、前端和独立 worker 即可。以下为**首次准备本地独立演示库**的示例。在仓库根目录的 PowerShell 中运行，使用项目要求的 Python 3.12、Node 24 和 pnpm 11。生成与训练步骤只需执行一次，保留已有的同名目录和版本。

```powershell
$env:APP_ENV = "test"
$env:DATABASE_URL = "sqlite:///./c11-demo.local.db"
$env:PRIVATE_FILE_ROOT = "$PWD\_work\c11-private"
$env:EXPERIMENT_REGISTRY = "$PWD\_work\c11-registry.json"
python scripts/dev.py --setup
Set-Location backend
$py = ".\.venv\Scripts\python.exe"
& $py -m app.modules.intelligent.simulation --count 5000 --seed 42 --out ../_work/c11-data
& $py -m app.modules.intelligent.training --dataset ../_work/c11-data --out ../artifacts/eta/c11-demo --seed 42
$sha = (Get-Content ../artifacts/eta/c11-demo/manifest.sha256 -Raw).Trim()
& $py -m app.modules.intelligent.experiment_register --version d11-seed42-v1 --dataset ../_work/c11-data --model-manifest ../artifacts/eta/c11-demo/manifest.json --model-sha256 $sha --registry $env:EXPERIMENT_REGISTRY
Set-Location ..
python scripts/dev.py
```

另开一个 PowerShell，从仓库根目录运行以下命令。两进程都在 backend 下解析相对数据库路径。

```powershell
$env:APP_ENV = "test"
$env:DATABASE_URL = "sqlite:///./c11-demo.local.db"
$env:PRIVATE_FILE_ROOT = "$PWD\_work\c11-private"
$env:EXPERIMENT_REGISTRY = "$PWD\_work\c11-registry.json"
Set-Location backend
.\.venv\Scripts\python.exe -m app.modules.intelligent.experiments --watch
```

打开 [本地实验页](http://127.0.0.1:5173/admin/algorithm-runs)，以管理员登录并启动综合实验。长期排队请检查 worker 与 API 是否使用同一配置。未登记、路网不匹配或模型未锁定时，按 [D11 训练说明](d11-random-forest-eta.md) 和 D12 登记步骤排查。示例使用本机生成的模型，外部模型须先独立核对可信清单摘要。

## 与 D12 已提交结果的对照

在 `68b4c80` 的后端上，以独立 SQLite 演示库运行 FULL。对照 [D12 已提交的报告](d12-evaluation.json)，使用相同配置、路网 campus-demo-v1、评估器 D12_V1 和模型版本 rf-e689d0fd957e91fd78f59874。两次运行的 Python、平台、代码提交与模型清单摘要有差异。此次核验依据仓库产物和本地运行，仍待 D 复核。

共读取 3,280 行，完成 180 项检查。未四舍五入的统计值允许绝对误差 1e-7。全轮和各阶段性能报告保留三位小数，容差为 0.000501 毫秒。分位数使用排序后的向上取整秩。

| 模块 | 数据与复算范围 | 本地结果及对照 |
| --- | --- | --- |
| 派单 | dispatch.jsonl 共 2,400 行。三场景 × 两策略 × 种子 42 到 51 × 每批 40 单。核对同场景、种子和订单的输入摘要，等待只计已接单，成功率以全部请求为分母。 | 64 项一致。派单文件 SHA-256 和 D12 相同，全部派单汇总相同。均衡等待降低 1.29%，低于 5% 目标。分布不均降低 16.74%。高峰成功率由 57% 提高至 59.5%，已接单平均等待由 39.55 秒增至 45.35 秒。 |
| ETA | eta-predictions.jsonl 共 750 行。5,000 条轨迹按 3,500 / 750 / 750 分为训练、验证、测试。只用独立测试集，正标签有效预测才计入 MAPE。 | 50 项一致。接驾、载客各 375 条。随机森林 MAE 为 0.608、0.651 分钟，MAPE 为 12.67%、13.48%，均达到初始阈值，MAE 仍高于历史均速。与 D12 的分段统计仅耗时不同。 |
| 路径 | routes.jsonl 共 100 行。核对 D12 的正确标记、不可达数、可达参考距离差小于 0.001 米及延时分布。路径连通性由服务端检查。 | 10 项一致。11 节点 18 边，100 组全部判断正确，含 47 组不可达。除耗时外与 D12 一致。 |
| 派单性能 | performance.jsonl 共 30 行。200 × 200，核对每轮编号、匹配摘要、各阶段与全轮均值、P95、最大值。范围从扫描到事务提交，排除建库和恢复。 | 56 项一致。每轮指派 199 单、等待 1 单，匹配摘要与 D12 相同。环境与耗时单列如下。 |

| 独立 SQLite 基准 | 平均毫秒 | P95 毫秒 | 最大毫秒 |
| --- | ---: | ---: | ---: |
| D12 已提交报告 | 562.615 | 783.428 | 789.781 |
| C11 本次运行 | 493.284 | 792.674 | 863.494 |

两次最大耗时均在 2,000 毫秒以内。教学合成结果不能推断真实道路精度或线上并发性能。运行记录中的原始文件保留在本机私有目录，仓库只附页面截图。

## 回归与截图

- 根目录运行 `python scripts/dev.py --check`。后端专项可在 backend 虚拟环境运行 `python -m pytest tests/test_c09_monitor.py tests/test_d12_experiments.py -q`。
- 在 frontend 下运行 `pnpm exec vitest run src/views/admin/experiments/c11.test.ts src/router/access.test.ts`。
- 本机独立演示库需有已成功的综合实验，API、前端和 worker 运行中。使用装有 Python Playwright 的环境从根目录运行 `python scripts/smoke_c11.py`。默认使用 Edge，也可用 BROWSER_EXECUTABLE 指定 Chromium。C11_DATASET 可覆盖演示版本。
- 浏览器脚本用真实接口验证角色跳转、分页、四类复算与重试，模拟产物损坏及后台中断响应，再丢弃首次真实 202 回执，刷新后以原键重放。仅登记一项新的路径任务。布局覆盖 320、390、820 和 1,280 像素。

[派单对比](c11/dispatch.png) · [原始记录翻页](c11/evidence.png) · [完整派单性能](c11/performance.png)
