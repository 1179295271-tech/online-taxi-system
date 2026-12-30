# C07 投诉申诉、爽约与异常处置（服务工单）

任务 C07（负责人 C，前置 C03、D04）。对应 FR-19、FR-21、FR-24。本轮交付司乘工单创建/查询/证据追加与后台受理、处置协议；D08 已接通异常终止及独立退款执行，共同验收说明见 [D08](d08-refund-recovery.md)。

## 交付内容

| 内容 | 位置 |
| --- | --- |
| 工单服务（提交/追加/处置/查询，实现 C01 `admin.ports.TicketService` 语义） | `backend/app/modules/admin/tickets.py` |
| 司乘路由 `ticket_router`：`POST /tickets`（API-040）、`GET /tickets`（API-041）、`GET /tickets/{id}`（API-074）、`POST /tickets/{id}/events`（API-075） | `backend/app/modules/admin/router.py`、`backend/app/main.py`（注册 `admin.ticket_router`） |
| 管理路由：`GET /admin/tickets`（API-073）、`POST /admin/tickets/{id}/resolve`（API-055） | `backend/app/modules/admin/router.py` |
| 测试 | `backend/tests/test_c07_tickets.py`（3 项） |

契约沿用 C01（`admin/schemas.py`：`TicketDTO/TicketEventDTO/CreateTicketRequest/AppendTicketEventRequest/ResolveTicketRequest/TicketType/TicketStatus/TicketEventType/TicketDecision`），未改 DTO。

## 行为约定

- **创建（API-040）**：仅相关司乘（订单乘客或该订单司机本人）可对本人的订单创建工单，否则 404；`ticket_type ∈ COMPLAINT/NO_SHOW/APPEAL/TERMINATE`；`evidence_file_ids` 必须是本人上传的 `EVIDENCE` 文件（否则 404）。首张证据文件挂在 `CREATED` 事件上，其余生成 `EVIDENCE` 事件（内容"提交证据材料"）；`content` 原文保留在工单与 CREATED 事件中。
- **异常终止时机**：`TERMINATE` 仅当订单 `status = IN_TRIP`（行程已开始）时可提交，否则 422 `INVALID_ARGUMENT`；开始前的取消仍走订单取消接口。
- **本人查询（API-041）**：`GET /tickets` 仅返回本人创建的工单（按 id 倒序分页），支持 `order_id`、`ticket_type`、`status` 筛选；管理员走 `/admin/tickets`。
- **详情（API-074）**：工单创建者、该订单的相关司乘或 ADMIN 可读，其他 404；返回 `TicketDTO`（事件、`evidence_file_ids`、处置结果）。
- **追加事件（API-075）**：创建者/相关司乘/ADMIN 可追加 `EVIDENCE`/`COMMENT`（`CREATED`/`RESOLVED` 由 schema 拒绝，不能伪造）；带 `file_id` 时须为本人 `EVIDENCE` 文件。已结单（RESOLVED）返回 409 `STATE_CONFLICT`。
- **后台受理**：管理员首次对 `OPEN` 工单追加事件即受理——状态置 `PROCESSING`、`handler_id` 记为经办管理员；此后该管理员可通过 `GET /files/{id}`（A 的 `authorized_file` 规则）读取工单关联证据。其他管理员对已被他人受理的工单追加或处置返回 409 `STATE_CONFLICT`。
- **后台处置（API-055）**：`ResolveTicketRequest {decision, reason, expected_status}`；`expected_status` 必须等于当前工单状态（否则 409 `STATE_CONFLICT`，details 带当前 status），已 RESOLVED 不可再处置；采用 `WHERE status = expected_status` 条件更新并写 `RESOLVED` 事件（内容为 reason，actor 为管理员）与 `audit_event`（object_type `SERVICE_TICKET`，action `RESOLVE`/`REJECT`，记录 before/after 与 decision）。
  - `decision=RESOLVED`：管理通过，`result=reason`、`valid_complaint=true`。
  - `decision=REJECTED`：驳回，同样结单（`status=RESOLVED`、`result=reason`，`valid_complaint=false`），审计 action 为 `REJECT` 以区分。
  - **异常终止**：`TERMINATE` 工单 `decision=RESOLVED` 委托 D08：实际观测有效时原子冻结实际账单、释放司机并结单；无效返回 409 `BILLING_REVIEW_REQUIRED`，工单保持待处理，订单转核查。`REJECTED` 可正常驳回结单。
- **幂等键**：D08 为异常终止批准接入持久化幂等，调用方应发送稳定 `Idempotency-Key`；同键同内容重放原 TicketDTO。为兼容旧客户端，头部暂可省略。其他工单处置和追加记录仍靠原 expected_status 与状态前置条件防重。
- `GET /admin/tickets` 支持 `ticket_type`、`status`、`order_id` 筛选与分页（按 id 倒序）。

## 验证

```sh
cd backend && .venv/bin/python -m pytest tests/test_c07_tickets.py -q   # 3 passed
.venv/bin/python -m app.export_api
cd ../frontend && pnpm run api
cd .. && python scripts/dev.py --check && python scripts/check_team_plan.py
```

- `test_c07_tickets.py`：
  1. 乘客建投诉工单（两张证据 → CREATED+EVIDENCE 事件与 `evidence_file_ids`）、他人/非 EVIDENCE 证据 404、无关乘客/管理员建单 403/404、契约校验 422、本人列表筛选、详情（本人/管理员 200，无关 404，未分配司机 404）。
  2. 行程未开始 `TERMINATE` 422；接单/到达/开始后司机提交 `TERMINATE` 并附证据；乘客可查看/追加；`CREATED/RESOLVED` 伪造 422；他人证据 404；无关乘客 404。
  3. 管理员列表与受理（首次追加 → PROCESSING + handler_id，受控证据从 404 变 200）、expected_status 冲突 409、RESOLVED 处置（result、RESOLVED 事件、审计、valid_complaint）、结单后不可再处置/追加、REJECTED 处置（审计 REJECT、valid_complaint=false）、TERMINATE 无观测转核查（BILLING_REVIEW_REQUIRED、保持 OPEN）与驳回结单、非管理员 403。
- 无新增表或迁移（service_ticket、ticket_event、audit_event、private_file 为既有表）。

## 待确认

- D08：已接通异常终止执行与退款服务；C09 消费方继续确认 `valid_complaint=true` 的已结单工单作为退款批准依据。退款独立发起，不由工单处置自动扣减或返款。
- [B08 乘客工单页面](B08-passenger-services.md)消费 `POST /tickets`、`GET /tickets`、`GET /tickets/{id}`、`POST /tickets/{id}/events`；`GET /files/{id}` 读取本人证据文件。
- Idempotency-Key 统一接入（C03 遗留）。

评审见 [PR #33](https://github.com/1179295271-tech/online-taxi-system/pull/33)，B08/D08 确认后把 C07 状态更新为 done。
