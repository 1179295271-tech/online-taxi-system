# D03 即时建单、查询、取消与唯一接单

从 `origin/dev 0dc3e4d` 开始，在提交前合入最新 `origin/dev d4a32aa`（B03）并重新生成公共契约，工作分支为 `feature/D03-order-lifecycle`。对应 FR-05/08/15/23/28、BR-04/05/07/08/12/13、AC-04。D03 服务、调用封装和数据库并发验证已交付；B04/C04 页面联调及组员评审待完成，任务保持 `in_progress`。

评审入口：[PR #16](https://github.com/1179295271-tech/online-taxi-system/pull/16)，目标分支 `dev`。

## 接口与调用

所有路径以 `/api/v1` 为前缀。金额和 ID 为字符串，时刻带 UTC 时区。命令必须带 Bearer 会话与 `Idempotency-Key`，更新命令必须带当前 `expected_version`。

| 接口 | 权限与行为 |
| --- | --- |
| `POST /orders` | 乘客，无需实名；使用本人有效 `quote_id`，`type=IMMEDIATE`，返回 201 OrderDTO |
| `GET /orders` | 本人乘客/司机；page/page_size/status/order_type/from/to，创建时间 `[from,to)`，id 倒序；兼容原 OrderSummary |
| `GET /orders/{id}` | 本人乘客、履约司机或管理员；他人订单与不存在统一 404 |
| `POST /orders/{id}/accept` | 合格司机；DISPATCHING 抢单；OFFERED 必须提交本人未过期、与当前占用一致的 offer_id |
| `POST /orders/{id}/cancel` | 乘客本人或管理员；开始前取消、原因留痕，释放司机/指派占用，返回 200 |

请求示例：

```http
POST /api/v1/orders
Authorization: Bearer <乘客访问凭据>
Idempotency-Key: order-create-unique-operation
Content-Type: application/json

{"quote_id":"<POST /quotes 返回的 quote_id>","type":"IMMEDIATE"}
```

接单请求为 `{"expected_version":1}`；取消请求为 `{"expected_version":2,"reason":"计划改变"}`。版本以实时响应为准。每次新的业务操作生成新键；同一次操作超时后复用原键及原请求内容。不能自动更换 expected_version 后继续使用原键。

前端 `src/api/order.ts` 提供 `createOrder/getOrder/listOrders/acceptOrder/cancelOrder`，复用 `http.ts` 的幂等请求头与生成类型；原 `orders(page)` 保持兼容。B04 提交、详情与 3 秒轮询可直接调用，C04 通过自己的大厅入口拿到订单 ID 和版本后调用接单，不通过本人列表读取待抢大厅订单。

OrderDTO 沿用 D01，追加兼容默认字段 `simulated`、`historical_basis_version`、`status_history`。日志包括原/新状态、事件、操作者、原因和业务时刻；司机电话脱敏。报价路线、费用和计价版本取持久化快照；未形成实际账单时实际金额与差额仍为 null。接驾路线、定位和接驾 ETA 暂无来源时返回 null。

## 事务与并发

- 外层命令接管鉴权查询已开启的 Session 事务，统一 commit/rollback，不无条件再次 begin。内部 C 资格和规则服务只读取。
- 首先插入 account_scope/action/request_key 唯一幂等记录，竞争失败回滚后锁定已完成记录。同摘要重放保存的 HTTP 状态和 OrderDTO，使用当前请求 trace；不同内容或目标返回 409 IDEMPOTENCY_CONFLICT；PROCESSING 返回 409 REQUEST_IN_PROGRESS，不能当成功。
- 固定 action 为 order.create/order.accept/order.cancel，请求键最长 100、区分大小写。成功结果、订单、司机占用、状态日志和 Outbox 同事务落库；失败全部回滚，保留原键重试。
- 锁序为幂等执行权 → 按 ID 排序账户 → 司机 → 车辆 → 订单，随后锁该订单有效指派。先读取关联 ID，锁后复核；取消/接单期间关联变化返回冲突，不能反向追加司机锁。C 的车型和资质依赖采用当前共享读取。
- 接单使用状态+版本的条件更新，并复核会话、账户、实名、资质、最新已存在的材料审核、车型、车辆归属/审核/启用、出车、占用、预约缓冲冲突和最终期限。历史种子允许无材料提交记录，沿用 C03 的历史资格约定。
- 建单验证报价归属、2 分钟有效期、即时出发时刻、启用车型和当前计价版本；不信任客户端费用。每个乘客最多一个即时未结束订单，待支付也占用；每个司机最多一个已接未结束行程。新增生成列唯一索引作为数据库兜底。
- 取消与接单竞争相同 expected_version 时最多一个命令发生转换，失败方刷新后重新确认。取消已接单会释放 busy_order_id，保留原司机/车辆/费用依据和日志。

主要冲突包括 STATE_CONFLICT（details 含 order_id/status/version）、ACTIVE_ORDER_EXISTS、DRIVER_BUSY、DRIVER_INELIGIBLE、RESERVATION_CONFLICT、QUOTE_CHANGED（含 EXPIRED/RULE_CHANGED）、IDEMPOTENCY_CONFLICT。临时锁冲突返回 REQUEST_IN_PROGRESS，调用方保留原键。

## 迁移与验证

新增 `d030001`，接在已合入 A04 的 `dde49d9e1056` 后，当前单 head。ride_order 增加两个虚拟生成列及唯一索引，MySQL 的 request_dedup.request_key 改为二进制排序规则。共 39 张业务表、332 列。升级前已有冲突占用会使唯一索引创建失败，应先核对冲突记录，不自动删除历史。

迁移已验证 SQLite 和独立临时 MySQL 8.4.0 的升级、Alembic check、D03 回退后再升级和回退到 base。若保留的幂等键在旧的大小写不敏感排序规则下会冲突，downgrade 会明确拒绝有损回退。

```sh
python scripts/dev.py --check
python scripts/check_team_plan.py
# 只对独立测试库配置 DATABASE_URL，并设置 APP_ENV=test：
cd backend
.venv/Scripts/python.exe -m pytest mysql_tests -q
```

Linux 使用 `.venv/bin/python`。MySQL 测试目录独立于默认 SQLite pytest；会向显式指定的测试库写入合成账户和订单并清理测试订单，禁止指向共享开发库。GitHub Actions 使用已有 MySQL 8.4 临时服务执行相同测试，数据库口令留在 CI 测试配置。

本地验证：合入最新 B03 后默认后端 354 项、前端 36 项；D03 专属 HTTP/事务测试 23 项；MySQL 并发 5 项全部通过，包含 50 名司机同单恰好一次成功、同司机两单竞争、10 轮取消/接单竞态、50 个同键建单全部重放同一结果、大小写键和摘要冲突。并发校验同时核对司机占用、状态版本、日志和 Outbox 数量。默认检查还包含 Ruff、Prettier、TypeScript 与 Vite 生产构建，结果以本次提交的最终验证记录为准。

## 交接与后续边界

B04/C04 消费新增 HTTP 契约及前端封装；C03 的 `validate_locked` 锁前提和资格原因码已按该文档落地复核，未改 C 的公共服务实现。接口目录、OpenAPI、D01 契约和 TypeScript 同步更新。

预约创建返回 RESERVATION_UNAVAILABLE，D06 再接入；既有有效指派的 accept/cancel 已实现，指派生成、拒单、30 秒应答/5 分钟最终超时 worker 仍由 D06 完成。优惠占用留 D07。到达/开始/结束、真实观测及冻结账单留 D04；支付留 D05；Outbox 已持久化，发布和 WebSocket 留 D10。教学模拟报价仅允许开发/测试，生产拒绝；消费页面继续显示 simulated 与来源。
