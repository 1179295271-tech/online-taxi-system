# D01 状态、事务与幂等

## 状态转换

创建即时订单进入 DISPATCHING，创建预约进入 SCHEDULED。创建动作不作为从无实体到实体的 transition 调用。纯状态规则见 policies.TRANSITIONS。

| 当前 | 事件 | 目标 | 业务服务仍需验证 |
| --- | --- | --- | --- |
| SCHEDULED | TRIGGER | DISPATCHING | 到预约出发前15分钟、未取消、仅一次触发 |
| DISPATCHING | OFFER | OFFERED | 合格可用司机、合法指派截止时间 |
| DISPATCHING/OFFERED | ACCEPT | ACCEPTED | 归属/资格/车型/占用/预约冲突/指派/未过期限 |
| OFFERED | REJECT/OFFER_TIMEOUT | DISPATCHING | 指派有效，排除本轮拒绝司机，未过最终期限 |
| ACCEPTED | ARRIVE | ARRIVED | 本人履约司机、版本一致 |
| ARRIVED | START | IN_TRIP | 本人履约司机，记录真实业务开始时刻 |
| IN_TRIP | END/APPROVED_TERMINATION | WAIT_PAYMENT | 合法结束或已批准工单、有效实测，冻结账单 |
| WAIT_PAYMENT | PAYMENT_CONFIRMED | COMPLETED | 可信核实或内部零元确认、唯一收款和结算 |
| SCHEDULED/DISPATCHING/OFFERED/ACCEPTED/ARRIVED | CANCEL | CANCELLED | 乘客本人/受权管理员，开始前，释放资源 |
| DISPATCHING/OFFERED | ACCEPT_DEADLINE | CANCELLED | 即时创建5分钟或预约出发后10分钟仍未接单 |

COMPLETED/CANCELLED 没有后继边。拒单到最终期限时直接执行最终取消命令，worker 重新读取权威状态。行程开始后不允许普通 CANCEL，使用受审批异常终止，保留实际观测与账单。

所有更新命令先查幂等重放，再校验 expected_version；重复已成功请求必须返回原结果，不能因版本已增加而报错。新命令成功后 version 加1，状态日志含原/新状态、事件、操作者、原因、业务时刻。位置上传不随每点推进订单状态版本，位置按 sampled_at 和去重序号处理。

## 幂等记录与重试

数据库已有 request_dedup，唯一范围为 account_scope/action/request_key。account_scope 为可信账户ID的规范表示，action 为稳定动作名（不把无限长订单路径写入32字符字段）。请求键限制为1–100个字母数字、点、下划线、冒号或连字符，前端建议使用UUID。

摘要采用已通过 Pydantic 验证的 model_dump(mode="json")，连同目标 order_id/offer_id/payment_id 等构成 envelope，规范化 JSON 后作 SHA-256。禁止把当前时间、trace_id、重新生成的随机字段放进摘要。时间按统一UTC规范后进入摘要，等价请求重试不改变内容。

| 记录情况 | 决定 | 后续行为 |
| --- | --- | --- |
| 不存在 | EXECUTE | 通过唯一约束竞争执行权 |
| 同范围、同摘要、COMPLETED | REPLAY | 返回保存的状态码与业务结果，trace由当前请求生成 |
| 同范围、不同摘要 | CONFLICT | 409 IDEMPOTENCY_CONFLICT |
| 同范围、同摘要、PROCESSING | IN_PROGRESS | 等待原事务或返回409 REQUEST_IN_PROGRESS，保留原键查询/重试 |

D01 的 replay_decision 是纯函数，不会插入记录或加锁。D03 实现同事务持久化业务结果，使用外层HTTP状态和data存入result_json。确定失败与回滚、处理中崩溃由事务和恢复流程处理，不能直接把PROCESSING当成功。

先获取幂等唯一行的执行权，之后进入下述业务锁序。幂等事务竞争不能形成反向依赖。支付渠道也使用自己的稳定请求键，外部结果UNKNOWN按原键查询，不因HTTP重试新建扣款。

## 事务和锁顺序

业务锁顺序为账户 → 司机 → 车辆 → 订单 → 活动 → 用户额度 → 支付记录，每类集合按ID排序。先读取关联ID形成候选快照，按上述顺序加锁并复核引用，若关系已变化回滚重读。不要先锁订单再回头锁司机。

订单接单的条件更新和司机占用唯一性必须同时满足；D拥有协调命令，C的资格服务在已有Session中复核并返回，不中途commit。预约触发/超时使用状态和期限条件，重复扫描只生效一次。

FastAPI现有get_db只提供Session，鉴权查询可能已触发autobegin。D03需定义统一的请求/命令事务边界，不能在已有事务中无条件再begin。内部服务接受同一Session只flush；外层命令负责commit/rollback。D01 Protocol不实现这一层持久事务。

订单变更、占用、日志、优惠以及Outbox在同一事务提交。对支付，渠道调用在不持业务行锁阶段发起或核实，之后短事务复核并应用结果。正常收入和成功支付去重，退款单独记录冲正。不能用数据库回滚撤销真实渠道扣款。

## 后续验证

D03 使用 MySQL 8.4 测试同单50并发、同司机多单竞争、取消接单竞态、幂等摘要冲突和重放。D05补重复通知、错误金额、外部成功本地失败与UNKNOWN恢复。D06补预约重复触发和最终超时。D01只证明契约与纯策略，不声称上述并发验收已通过。
