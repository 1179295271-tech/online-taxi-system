# C06 履约导航、司机评价与收入页

任务 C06（负责人 C，前置 C04、D04）。对应 FR-07、FR-17、FR-18、FR-19。履约页见 PR #27，司机收入见 PR #28，司机评价由 [B07](B07-order-reviews.md) 接入。

## 一、履约页（PR #27 已合入）

| 内容 | 位置 |
| --- | --- |
| 司机履约组合式 `useTrip` | `frontend/src/views/driver/useTrip.ts` |
| 司机履约页 `Trip.vue` | `frontend/src/views/driver/Trip.vue` |
| 工作台入口 | `frontend/src/views/driver/Home.vue`（抢单成功跳转 `/driver/trip`；"进行中的行程"链接） |
| 路由与权限 | `frontend/src/router/index.ts`（`/driver/trip`）、`router/access.ts`（仅 DRIVER） |
| 复用 | `src/api/order.ts` 的 `arriveOrder/startOrder/endOrder/getOrder/listOrders`（D04/D03 已提供）、`TripMap` 组件（B03） |

- **当前行程**：取本人最近订单列表中状态在 `ACCEPTED/ARRIVED/IN_TRIP/WAIT_PAYMENT` 的第一条读详情；没有则显示"暂无进行中的订单"。
- **只有本人订单**：`getOrder`/`listOrders` 按司机身份过滤；401/403/404 时清空订单并停止轮询。
- **按钮与 D04 命令**：ACCEPTED → 到达上车点；ARRIVED → 开始载客；IN_TRIP → 结束载客。命令体只发送 `{expected_version}`；版本取最近服务端响应；不提交金额/时间/里程。
- **幂等键**：同操作同版本结果未知重试沿用原键；成功或 STATE_CONFLICT 后换新键；409 自动刷新并提示重新核对。
- **结束返回 200 仍需看 status / billing_status**：`REVIEW_REQUIRED` 保持 `IN_TRIP` 并显示核查原因；`FROZEN/WAIT_PAYMENT` 提示账单已冻结等待乘客支付。
- **实际观测与预估分开**：预估区（预估费 + 送达 ETA）与"实际观测（服务端）"（`actual_distance_m/actual_duration_s/actual_fare/fare_difference` + `observation_source`）分开展示。
- **轮询**：未完成/未取消时每 3 秒刷新；页面隐藏暂停、恢复可见立即刷新；网络失败保留上次快照。
- **地图**：复用 `TripMap`（起点/终点/送达路线，仅 GCJ02），标注路线来源与距离。

## 二、司机收入（本 PR）

| 内容 | 位置 |
| --- | --- |
| `GET /api/v1/drivers/me/income`（API-020 → implemented） | `backend/app/modules/driver/router.py`、`driver/income.py`（driver_income）、`driver/schemas.py`（DriverIncomeDTO 等） |
| 后端测试 | `backend/tests/test_c06_income.py`（1 项，基于 D05 支付成功后的真实 INCOME 流水 + 合成 REFUND 冲正） |
| 收入 API 与组合式 | `frontend/src/api/driver.ts`（driverIncome）、`views/driver/useIncome.ts`（incomeFilters + useIncome） |
| 收入页 `/driver/income` | `frontend/src/views/driver/Income.vue`、`views/driver/Home.vue`（"我的收入"入口）、`router/index.ts` + `access.ts`（仅 DRIVER） |
| 前端测试 | `views/driver/c06.test.ts`（+2 项收入）+ `router/access.test.ts`（+1 项） |

### 接口约定（API-020）

- 鉴权：仅 DRIVER（乘客/管理员 403，未登录 401）。
- 查询参数：`from` / `to`（带时区时刻，可省略；按 `occurred_at` 过滤，左闭右开 `[from, to)`；`from >= to` → 422 `INVALID_ARGUMENT`）；`page`（≥1）、`page_size`（1–100，默认 20）。
- 响应 `DriverIncomeDTO`：`from_at`、`to_at`（回显过滤区间，可空）、`summary`（`total_income`、`total_refund`、`net_income`、`entry_count`）、`entries`（`Page[IncomeEntryDTO]`：`id/order_id/order_no/entry_type/amount/occurred_at`）。
- 口径：只读 `settlement_entry` 结算事实，不重算费用、不改写流水。`entry_type=INCOME` 入账为正、`REFUND` 退款冲正为负（设计表：收入非负、退款非正）；`total_income` = INCOME 合计；`total_refund` = REFUND 冲正合计的绝对值；`net_income` = 区间全部流水的有符号合计；`entry_count` 为区间内全部流水条数；`entries` 按 `occurred_at` 倒序、`id` 倒序分页。`summary` 始终按整个区间统计，不随分页变化。
- 退款冲正由 D08 写入（尚未合入）；当前仅 D05 的 INCOME 流水，测试中用合成 REFUND 流水验证冲正汇总。

### 前端

- 日期筛选沿用乘客历史口径：选日期（含结束日）→ 北京时间当日零点/次日零点 → UTC ISO 传 `from`/`to`；开始晚于结束时就地提示、不请求。
- 汇总卡片显示期间收入 / 退款冲正 / 净收入 / 流水条数；流水列表显示订单号、类型（行程收入 / 退款冲正）、有符号金额与北京时间；支持上一页/下一页。
- `useIncome` 只采用最新一次请求的响应，失败保留上次快照并页内提示；`/drivers/me/income` 错误已加入全局弹窗排除名单（同名页内提示避免反复弹窗）。

## 三、司机评价（B07）

司机主页进入“我的评价”（`/driver/reviews`）。页面通过 `GET /drivers/me/reviews`（API-021）读取本人收到的评分和文字，按时间倒序展示。刷新回到第一页，平均评分按全部评价计算。未收到评价时显示“暂无评分”。统计规则、权限与联调步骤见 [B07](B07-order-reviews.md)。

## 未完成（待提供方任务）

- 司机端位置上报（C05 的 `POST /drivers/me/locations` 已有接口）与导航提示可在收尾时接入。

## 验证

```sh
cd backend && .venv/bin/python -m pytest tests/test_c06_income.py -q   # 1 passed
.venv/bin/python -m app.export_api
cd ../frontend && pnpm run api && pnpm run test && pnpm run build   # 7 files / 63 tests
cd .. && python scripts/dev.py --check
python scripts/check_team_plan.py
```

- `test_c06_income.py`：初始为空；D05 支付成功后 INCOME 流水进入汇总与列表；合成 REFUND 冲正后 `total_refund`/`net_income`/倒序；`[from, to)` 区间过滤；汇总不随分页变化；非法区间 422；角色 401/403。
- `c06.test.ts` 现有 10 项（履约 8 + 收入 2）：收入日期筛选整日换算、收入加载最新响应覆盖与失败保留快照；`access.test.ts` `/driver/trip` 与 `/driver/income` 仅 DRIVER。
- 无迁移（settlement_entry 为既有表）。

评审见履约页 [PR #27](https://github.com/1179295271-tech/online-taxi-system/pull/27) 与司机收入 [PR #28](https://github.com/1179295271-tech/online-taxi-system/pull/28)。评价页随 B07 送审，待 C 确认。
