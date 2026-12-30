# D08 异常终止、退款与恢复

负责人 D，依赖 C07 工单、D04 实际观测、D05 结算与 A05 PaymentPort。C09 负责后台交互；本任务交付接口、前端请求封装和事务服务。

## C07 异常终止

沿用 `POST /admin/tickets/{id}/resolve`，`TERMINATE` 工单提交 `decision=RESOLVED`、`expected_status=OPEN/PROCESSING` 和原因，建议始终带稳定 `Idempotency-Key`。为兼容 C07 旧客户端，未带键时由服务端生成单次键；只有带原键重试才能重放原响应。其他工单的处置协议保持 C07 行为。

- 仅有效管理员、本人受理或尚未受理的工单可以批准；订单须仍为 `IN_TRIP` 且司机占用一致。
- D08 在加锁前接管命令，按排序账户→司机→车辆→订单→工单锁序复核。复用 D04 `trip.freeze_bill`：只用载客实际观测、原锁定计价快照计算费用，接驾不收费。
- 观测有效时：`APPROVED_TERMINATION` 推进 `WAIT_PAYMENT`，冻结实际里程/时长/账单并释放司机；工单结单、RESOLVED 事件、审计和订单 Outbox 在同一事务提交。正常结束、重复批准或另一张终止工单最多一个成功转换。
- 缺少或异常观测时：409 `BILLING_REVIEW_REQUIRED`，订单保持 `IN_TRIP/REVIEW_REQUIRED`，无实际账单，司机仍占用，工单保持待处理。审计保留尝试；相同核查原因不重复推进订单版本。后续可信有效观测具备后可重试。不会手填费用或按预估账单收费。
- 终止不会自动退款：尚未支付则等待支付实际账单；已成功支付的退款必须通过下面的独立命令执行。

## C09 批准退款

`POST /admin/refunds`，携带 `Idempotency-Key`，正文：

```json
{"ticket_id":"123","payment_id":"456","amount":"3.00","reason":"核实工单后退款"}
```

返回 201 `Result<RefundDTO>`，状态为 `PENDING/UNKNOWN/CONFIRMED/FAILED`。金额与 ID 都是字符串。DTO 包含原支付、订单、工单 ID、渠道参考、确认时刻、更新时间及 `last_error`；不暴露内部渠道请求键。

必须是管理员，工单属于该订单且已 `RESOLVED`、`valid_complaint=true` 并有处理人。C07 原有处置协议表示该工单获支持；具体正退款金额由管理员在退款命令中决定，服务端复核成功支付和可退余额。驳回、未结单、其他订单的工单不能退款。

一张工单最多一个退款意图，绑定支付、金额和原因；不同 HTTP 键且内容相同也返回原退款，不重复发起。变更内容返回 409 `IDEMPOTENCY_CONFLICT`。退款失败后若经重新审查需要再次执行，应创建新的有效工单，原失败流水保留。

只有 `COMPLETED` 且原支付 `SUCCEEDED`、冻结账单与原 INCOME 一致才能退款；金额必须大于零。该支付的 `PENDING/UNKNOWN/CONFIRMED` 退款总额不得超过实收；失败才释放可退余额。并发不同工单也受原支付/订单锁和最新余额复核约束。

`GET /admin/refunds/{id}` 是管理员授权的实时核实入口，按原渠道键查询；未提交成功时仅以原键补提交。前端 `createRefund/getRefund/resolveTicket` 位于 `src/api/admin.ts`。HTTP 创建键重放原响应（可能仍为 UNKNOWN），实时状态通过 GET 获取。

## 持久化与渠道恢复

先提交 `refund_record` 与独立随机渠道键，再释放事务调用 A05 `query_refund/refund`，最后短事务核对 provider、原支付交易号、金额、请求键和渠道参考。超时/不可用保留 UNKNOWN，不假定失败或成功。渠道成功而本地提交失败时，worker/GET/原键重试会查询同一退款并恢复。

仅 `CONFIRMED` 写一次 `settlement_entry(entry_type=REFUND, reference_id=refund.id, amount=-退款额)`，由现有唯一索引兜底；原 INCOME、支付成功记录、实际账单、订单完成状态、实际轨迹均保留。重复/乱序渠道结果不回退已确认状态。失败终态若出现相矛盾结果返回核查冲突，不自动冲正。

锁序：幂等声明→排序账户→司机→车辆→订单→工单→支付→退款（集合按 ID）→事件。余额与事件存在性用 MySQL 当前锁定读，避免旧快照误判。业务锁内没有渠道调用。退款审计保存请求与核实过程，`refund_changed` Outbox 保存订单版本；A06 对暂不识别的事件发 resync 提示，D10 自动发布仍属后续任务。

在 backend 虚拟环境执行：

```powershell
python -m alembic upgrade head
python -m app.workers --reconcile-refunds --limit 100
```

可重复执行，未决记录按更新时间/ID分批扫描，每笔独立事务。与支付恢复一样由部署方周期启动该一次性命令。测试渠道仅供开发/测试，生产未配置真实退款渠道时拒绝执行 TEST 退款。迁移 `d080001` 增加批准工单、操作人、原因、更新时间、错误码及工单唯一约束，历史行保留且新增列允许空；缺少批准依据的历史未决行要求人工核查，不自动发起资金操作。

## 验证与边界

SQLite/HTTP 覆盖权限与工单归属、实际账单、金额/渠道结果校验、原键重放、未知/失败恢复、渠道成功本地失败、终止与核查。MySQL 8.4 覆盖 50 并发原键退款、50 不同键同工单、50 并发核实唯一冲正、不同工单余额争抢、50 终止重放及正常结束竞态。`python scripts/dev.py --check` 验证全量后端、前端类型/测试/构建，MySQL 另跑 `pytest mysql_tests -q` 并验证升级/降级/重升及 Alembic check。

退款不自动恢复已核销优惠、不重写名额；优惠是否恢复仍按共同业务规则等待评审。已同步合入 D07：正常结束与异常终止共用账单冻结和优惠最终门槛复核，实际费用不达门槛时释放预留，支付成功后核销，退款后保持原优惠计数。C09 页面、真实支付渠道和 D10 自动事件发布分别保持自身任务归属。
