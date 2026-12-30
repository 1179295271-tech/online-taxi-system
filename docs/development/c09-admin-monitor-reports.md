# C09 订单监控、报表与退款页面（监控与报表部分）

任务 C09（负责人 C，前置 C07、D05、D08）。对应 FR-18、FR-20、FR-23、FR-24、FR-27。本轮交付后台订单监控（`GET /admin/orders`）与运营报表（`GET /admin/reports`）及对应后台页面；退款处理（`POST /admin/refunds` 与退款页面）依赖 D08，待其合入后补。

## 交付内容

| 内容 | 位置 |
| --- | --- |
| 后台订单监控 `GET /admin/orders`（API-054 → implemented） | `backend/app/modules/admin/router.py`、`monitoring.py`（list_admin_orders）、`schemas.py`（AdminOrderDTO / AdminOrderLogDTO） |
| 运营报表 `GET /admin/reports`（API-060 → implemented） | `monitoring.py`（admin_report）、`schemas.py`（AdminReportDTO 等） |
| 后台页面：订单监控 `/admin/orders`、运营报表 `/admin/reports` | `frontend/src/views/admin/Orders.vue`、`Reports.vue`、`useMonitor.ts`；`api/admin.ts`；`router/index.ts` + `access.ts`（仅 ADMIN）；`views/admin/Home.vue` 入口 |
| 测试 | `backend/tests/test_c09_monitor.py`（2 项）、`frontend/src/views/admin/c09.test.ts`（3 项）、`router/access.test.ts`（+1） |

## 行为约定

### GET /api/v1/admin/orders（后台订单监控）

- 鉴权 ADMIN。
- 查询：`from`/`to`（按下单时间 `created_at` 左闭右开 `[from, to)`）、`status`（OrderStatus）、`order_type`、`order_no`（完整订单号精确匹配）、`abnormal`（`true`=仅异常；`false`=仅非异常）；`page`/`page_size`（1–100，默认 20）；按 `created_at` 倒序、`id` 倒序。
- **异常定义**：`billing_status = REVIEW_REQUIRED`（观测待核查）或存在未结工单（`service_ticket.status ∈ OPEN/PROCESSING`）。
- 响应 `Page[AdminOrderDTO]`：订单摘要（`order_no/order_type/status/display_status/version/vehicle_type_id`）、乘客（id/name）、司机与车辆（id/name/plate，可空）、`created_at/appointment_at/accepted_at/ended_at/paid_at`、`estimated_fare/actual_fare`、`billing_status/billing_review_reason`、`payment_status`（最近一条支付记录）、`open_tickets`、`status_history`（全流程 OrderStatusLog：from_status/to_status/event/actor_id/reason/occurred_at）。
- 错误：`from >= to` 或非法筛选值 422 `INVALID_ARGUMENT`；非管理员 403；未登录 401。

### GET /api/v1/admin/reports（运营报表）

- 鉴权 ADMIN。查询：`from`/`to` 必填（带时区，左闭右开，区间 ≤366 天）、`vehicle_type_id` 可选。
- 响应 `AdminReportDTO`：
  - `orders`：区间内 `created_at` 落入的订单 → `total/immediate/reservation/completed/cancelled/abnormal_observation`（`billing_status=REVIEW_REQUIRED`）/`by_status` 各状态计数。
  - `payments`：成功收款 = `payment_record.status=SUCCEEDED` 且 `confirmed_at` 落入区间 → `succeeded_count/succeeded_total`。
  - `settlements`：司机结算流水 = `settlement_entry.occurred_at` 落入区间 → `income_total/income_count`、`refund_total/refund_count`（REFUND 负数金额合计的绝对值）、`net_income`（INCOME 合计 − REFUND 合计，有符号）。
  - `daily`：区间内每个北京时间日期 → `orders_created`（按下单时间）、`payments_succeeded/collected_total`（按收款确认时间）；覆盖 `[from, to)` 换算出的全部北京时间日期。
  - `definitions`：中文口径字典，直接在响应里给出（验收"时间区间和统计分母明确"）。
  - 车型过滤：给 `vehicle_type_id` 时，订单、成功收款与结算流水都只统计该车型关联订单，订单计数分母同步为过滤后的订单。
- 错误：区间非法 / 超过 366 天 / 车型不存在 422；非管理员 403。

### 前端

- `/admin/orders`：日期区间、状态、类型、订单号、仅看异常筛选；订单卡片展示计费状态、异常提示（待核查/未结工单）、支付状态与可展开的全流程状态轨迹；分页。日期按北京时间整日转左闭右开（`adminRange`）。
- `/admin/reports`：默认最近 7 天（北京时间）+ 车型筛选；汇总卡片（订单/完成取消/成功收款/司机收入/退款冲正/净收入）、按状态分布条形图、每日趋势表（含条形）、统计口径说明；`useAdminOrders/useAdminReport` 只采用最新响应、失败保留上次快照。
- 权限：`/admin/orders`、`/admin/reports` 仅 ADMIN（`access.ts`）；其他角色回各自首页。后台首页增加"订单监控 / 运营报表"入口。

## 未完成（待 D08）

- `POST /admin/refunds`（API-061，D 提供）与退款处理页面：D08 合入后补；报表暂不含退款记录（refund_record）维度，仅展示 D05/D08 的司机结算流水（INCOME/REFUND）。

## 验证

```sh
cd backend && .venv/bin/python -m pytest tests/test_c09_monitor.py -q   # 2 passed
.venv/bin/python -m app.export_api
cd ../frontend && pnpm run api && pnpm run test && pnpm run build
cd .. && python scripts/dev.py --check && python scripts/check_team_plan.py
```

- `test_c09_monitor.py`：监控条目字段与状态轨迹（CREATE→ACCEPT→ARRIVE→START）、状态/订单号/时间筛选、异常（未结工单、待核查观测）、分页与权限；报表初始（WAIT_PAYMENT 1 单、收款 0、净收入 0）、支付成功后成功收款与收入各 1 笔且完成 1、合成 REFUND 冲正后净额变化、车型过滤、区间与权限校验。
- `c09.test.ts` 3 项：日期整日转左闭右开；报表默认最近 7 天（含跨 UTC 16:00 边界）；订单/报表加载保留上次快照并只采用最新响应。`access.test.ts` 增加 `/admin/orders`、`/admin/reports` 仅 ADMIN。
- 无迁移（只读 ride_order/order_status_log/payment_record/settlement_entry/service_ticket）。

## 待确认

- D08：退款执行接口与退款页面待其合入后补；报表是否需要增加退款记录维度待 D08 字段确定。
- `GET /drivers/me/income` 与本报表 `settlements` 共用同一 `settlement_entry` 事实与口径。

评审见 [PR #38](https://github.com/1179295271-tech/online-taxi-system/pull/38)，D05/D08 确认后把 C09 状态更新为 done。
