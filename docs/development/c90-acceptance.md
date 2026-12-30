# C90 司机后台和数据验收

验收基线 `dev@bf81a2a`（已含 D11 PR #40、D12 PR #43 与 C11 PR #44）。复核范围对应 FR-13～FR-27：审核、出收车、履约、收入、申诉（工单）、后台监控报表与仿真数据复现。C11（实验结果页面与报表核验）由成员 B 交付并合入，本验收按其交付文档与测试复核。A90（PR #25）按基线 `dev@a905742` 记录，尚待更新到最新 dev；D90（PR #45，`a169008`）已合入，本分支已同步 D90 并再次通过全量检查（616 后端测试）；B90 未提交。

## 本机复验

```sh
python scripts/dev.py --check
python scripts/check_team_plan.py
```

- 本轮 `dev.py --check`：Team plan 42 tasks / 82 operations 通过，ruff 通过，**600 项后端测试通过**，**18 个前端测试文件 163 项通过**，Prettier、vue-tsc、Vite 生产构建通过。同步 D90 后（`bbf6c8b`）再次运行：**616 项后端测试 + 163 项前端测试通过**，构建通过。
- D11 新增 `training` extra（scikit-learn），本机复验前需按 README 执行 `python scripts/dev.py --setup`，或在 backend 虚拟环境运行 `python -m pip install -c requirements.lock -e ".[dev]"`。
- C 侧后端专项（109 项）：

```sh
cd backend && .venv/bin/python -m pytest -q tests/test_c01_contracts.py tests/test_c02_catalog.py tests/test_c03_qualification.py tests/test_c04_online_hall.py tests/test_c05_locations.py tests/test_c06_income.py tests/test_c07_tickets.py tests/test_c08_admin_catalog.py tests/test_c09_monitor.py tests/test_c10_simulation.py
# 109 passed（c01 73 / c02 4 / c03 8 / c04 3 / c05 3 / c06 2 / c07 3 / c08 7 / c09 2 / c10 4）
```

- C 侧前端专项（7 文件 / 66 项）：

```sh
cd frontend && pnpm exec vitest run src/views/driver/c06.test.ts src/views/admin/c09.test.ts src/views/admin/refunds.test.ts src/composables/orderStream.test.ts src/views/passenger/b06.test.ts src/router/access.test.ts src/views/admin/experiments/c11.test.ts
# 7 files / 66 tests passed
```

- 本轮变更：`test_c06_income.py` 增“其他司机只看到本人空收入”对照，补齐 A90 为 AC-07 留的待补项。未发现需修复的功能失败项。

## C 流程复核（司机后台与数据）

| 流程 | 复核入口（测试） | 结果 |
| --- | --- | --- |
| 审核与资格 | `test_c03_qualification.py`（司机实名审核全链路、驳回/版本冲突、证据缺失不可通过、账户启停会话失效、资格 inspect）；`test_c04_online_hall.py`（未审核/车辆不可用不可出车） | 通过 |
| 出收车与接单大厅 | `test_c04_online_hall.py`（出收车班次与幂等、大厅过滤、位置过期 `LOCATION_STALE`、抢单） | 通过 |
| 位置与载客观测 | `test_c05_locations.py`（校验/去重/仅 IN_TRIP 转交真实 D04 `TripObservationService`：基线 VALID、重放、异常跳点 SUSPECT→REVIEW_REQUIRED、模拟器 5 秒等距） | 通过 |
| 履约 | `c06.test.ts`（当前订单、到达/开始/结束、实测与预估分开、REVIEW_REQUIRED、版本冲突刷新、轮询）；`orderStream.test.ts`（推送接入、低版本丢弃、断线回退轮询）；`b06.test.ts`（预约提交、待触发轮询、取消、报价变化按原预约时刻重询）；`test_d04_trip.py` | 通过 |
| 收入 | `test_c06_income.py`（D05 真实支付成功 → INCOME 流水；合成 REFUND 冲正；`[from,to)` 区间；分页汇总；角色 403/401；其他司机隔离） | 通过 |
| 申诉与工单 | `test_c07_tickets.py`（司乘提交/证据/越权 404、管理员受理后受控证据、处置与审计、TERMINATE 与 D08 联动、驳回） | 通过 |
| 后台配置 | `test_c08_admin_catalog.py`（车型/车辆启停与审核约束、计价版本重叠/不可变/试算 24.60 与 27.60、优惠活动与可用目录、`promotion_version` 快照） | 通过 |
| 后台监控报表 | `test_c09_monitor.py`（订单监控字段/状态轨迹/异常筛选/权限；运营报表：成功收款与司机结算逐项对账、合成冲正、车型过滤、口径 `definitions`、区间校验）；`c09.test.ts`、`refunds.test.ts`（报表加载、退款同键重试、按编号刷新核实） | 通过 |
| 实验页面与报表核验 | C11（队友交付）：`c11.test.ts` 通过；其交付文档记录对 D12 已提交报告的 180 项复算一致（派单 64 / ETA 50 / 路径 10 / 性能 56），运营报表与实验记录口径分开 | 已复核（依据文档与测试） |
| 仿真数据复现 | 见下节 | 通过 |

### 仿真数据复现（C10）

- 小样例：`python -m app.modules.intelligent.simulation --count 60 --seed 42 --out <空目录>` 的输出与仓库 `data/simulation` 的 git blob 字节一致（trajectories.jsonl sha256 `7c67c984…`，manifest.json `1b8b5e24…`；Windows 工作区检出的 CRLF 属行尾差异，不影响 blob）。
- 全量计划：`--count 5000 --seed 42 --out <空目录>` 两次生成：均为 5000 行、5000 个唯一 trajectory_id，train 3500 / validation 750 / test 750（11 个日期批次，批次不跨集合，PICKUP/SERVICE 各集合都有）；两次 trajectories.jsonl sha256 同为 `ceb9ec1c…`、manifest.json 同为 `01df676a…`；约 1.3 秒完成；全部行通过 `TrajectorySample` 校验。
- 标签只来自路网边长/限速与独立扰动（`test_c10_simulation.py` 验证沿有向边连通、距离=边长和、时长≥不限速下界、种子可复现），无预测标签回流；最低量 train+validation ≥ 1000、test ≥ 200 满足。

## AC-01 至 AC-16 逐项证据（C90 复核）

| 验收 | C90 复核证据 | 结论 |
| --- | --- | --- |
| AC-01 验证码 | `test_a02_registration.py`、`test_a04_auth.py`（全量回归通过）；A90 文档 | A 负责，回归通过 |
| AC-02 即时单全程 | 审核 C03 → 出车/接单 C04 → 位置/观测 C05 → 履约 C06 → 冻结/支付 D04/D05 → 收入 C06（`test_c06_income` 用 D04 建单到 D05 支付成功后的真实流水）→ 报表 C09（`test_c09_monitor`）；评价 B07 | 分段测试串联通过；整链路浏览器证据由 B90 补 |
| AC-03 预约 | `test_d06_scheduling.py`（30 分钟–7 天、±10 分钟缓冲冲突、触发/超时/最终取消）；`b06.test.ts`（取消预约停止轮询、`QUOTE_CHANGED` 按原预约时刻重询、断线同键重试） | 通过 |
| AC-04 并发接单 | `mysql_tests/test_d03_concurrency.py` 等（CI MySQL 8.4 job）；SQLite 全量回归通过 | D90 在候选版本留存 CI 链接 |
| AC-05 改派超时 | `test_d06_scheduling.py`（拒单/30 秒应答超时回派、最终无人接单取消） | 通过（D 主，C 的 B06 页面已接） |
| AC-06 支付幂等 | `test_d05_payment.py`（重复/迟到通知、金额与引用不符、超时恢复、唯一 INCOME、零元）；`test_c06_income` 验证收入只记一笔 | 通过 |
| AC-07 权限 | C03（未审/驳回/停用会话立即失效）、C04（未通过资质/车辆不可用不可出车）、C06 收入（本人、其他司机隔离、乘客/管理员 403、未登录 401，本轮补其他司机对照）、C07 工单（无关用户 404）、C09 管理接口仅 ADMIN、C08 管理接口 403；A03/A04/A06/D03 | 通过（A90 留的收入对照已补） |
| AC-08 版本与报表 | C08（计价版本不可变、时间重叠 409、按时刻取版本、旧版本快照不变）；C09 报表（同一批真实支付 + REFUND 流水逐项对账 collected/income/refund/net/daily，口径 `definitions` 随响应返回）；D04 锁定规则冻结账单；D07 优惠单由 D07/D90 复核 | C 侧通过；带优惠订单对账由 D07/D90 联合复核 |
| AC-09 分享导出 | `test_b08_sharing.py`、`b08.test.ts`（全量回归通过） | B 负责，回归通过 |
| AC-10 派单对比 | C10（5000 条同种子可复现、集合切分无泄漏）；C11 复算三场景派单 64 项与性能 56 项与 D12 一致（见 c11 文档） | 通过（D90 保留同候选版本 CI 链接） |
| AC-11 路线与 ETA | `test_c10_simulation.py`（轨迹沿路网有向边、距离/时长下界）；`test_d02_routing.py`、`test_d11_eta.py`、`test_d12_experiments.py`（全量回归通过）；C11 复算 ETA 50 项、路径 10 项一致 | 通过 |
| AC-12 工单 | `test_c07_tickets.py`（提交/证据/受理/处置/审计/受控证据）；`test_d08_refunds.py`（TERMINATE 终止与退款）；B08 乘客工单页 | 通过 |
| AC-13 地图降级 | `test_b03_map.py`、`test_d02_quote.py`（全量回归通过） | B 负责，回归通过 |
| AC-14 分段时间 | B09（C 完成）：`orderStream.test.ts` 与 `Detail.vue`/`Trip.vue` 分段 ETA（接驾/送达）与位置 15 秒标旧、断线回退轮询；`test_d02_quote.py`、`test_d11_eta.py` 分段预测与回退来源 | 通过 |
| AC-15 预估与实付 | C08 试算（`test_c08_admin_catalog.py`：12km/28min 优惠 5 元 = 24.60，13km/32min = 27.60）；D02/D04 测试；B05 页面 | C 侧通过（试算与 FareService 同源） |
| AC-16 优惠核销 | C08（活动版本、额度与限次、可用优惠目录、`total_refund`/净额）；`test_d07_promotions.py`（D 主：预占/释放/核销）；A05 渠道重试 | D 主，C 侧配置与目录通过 |

## 结论与遗留

- C 侧复验无阻塞项：全量回归 600 后端 + 163 前端测试通过，C 流程与仿真数据复现证据齐全。
- 待汇合：A90 的验收文档基于旧基线 `dev@a905742`，需其更新到最新 dev 的回归结果；B90（浏览器全流程）尚未提交；D90（并发/算法）已合入（PR #45，`a169008`，证据见 [D90 文档](d90-core-acceptance.md)）。全部通过后由组内从 dev 创建到 `main` 的发布 PR（当前远端尚无 `main` 分支，发布前先建 `main` 或由组长完成）。
- 带优惠订单在运营报表中的逐笔对账（AC-08/AC-16）与 D90 联调时用其优惠订单样例补充；本表所列 C 侧统计口径已由 `test_c09_monitor.py` 用真实支付/结算流水验证。

评审见 [PR #46](https://github.com/1179295271-tech/online-taxi-system/pull/46)，A90/B90/D90 汇合后进入发布 PR。
