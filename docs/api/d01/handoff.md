# D01 交接清单

| 接收成员 | 可以立即使用的交付 | 需要回复确认的事项 |
| --- | --- | --- |
| A / A01 | Actor、IdentityPort、PaymentPort、TrustedPaymentResult、错误fixture | current账户角色与实名检查签名；错误模型最终归入core时保留字段；支付适配器仅返回可信结果 |
| B / B01 | QuoteRequest、QuoteDTO、OrderDTO、Command、FareDTO、成功/失败JSON与TS类型 | 页面必需字段；预约时刻与null；报价变化重新确认；选中节点让乘客确认 |
| C / C01 | EligibilityRequest/DriverEligibility、PricingSnapshot、LocationPort、履约命令与订单详情 | 资格拒绝原因码、锁内复核、司机ID与账户ID区分；材料审核与占用的写入边界 |
| C / C10 | TrajectorySample及样例 | trajectory_id/batch_id、独立随机标签、业务时钟、路网/模拟器版本与划分方式 |
| D / D02–D06 | schemas、policies、ports、样例、测试 | 分阶段实现算法/事务/HTTP，不重复另起同义字段 |

当前交付标记为implemented-contracts-pending-team-review。测试成功不等于A/B/C已认可，任务表保留in_progress。组员可在D01 PR逐项留言确认，记录必要字段调整后再合入并标done。

## 服务责任

IdentityPort和DriverEligibilityPort由A/C提供实现；D调用它们。OrderPort、FarePort、RoutePort和EtaPort由D在后续任务实现。PaymentPort由A协助渠道适配器，PaymentService由D核实与落账。Protocol方法签名描述调用约定，不会自动创建服务或路由。

PricingSnapshot为内部Decimal规则，wire金额仍用字符串。内部协议允许共享业务Session，外层OrderService持事务。quote先取得只读版本快照和算法结果，下单再复核锁定。

refund/query_refund使用独立TrustedRefundResult与PENDING/CONFIRMED/FAILED/UNKNOWN状态，实际退款业务在D08实现；退款后的优惠返还规则仍待需求评审，D01不追加返券。

## fixture使用

fixtures/manifest.json列出文件、Pydantic类型和预期HTTP场景。前端使用固定JSON构造MSW或自有测试替身，明确模拟。不是向现有服务器发送这些请求就会成功，当前运行OpenAPI仍无POST /quotes、POST /orders或付款接口。

成功样例包括正式报价、即时/预约创建请求、待派单、已接单、已完成及支付未知/成功。异常包括STATE_CONFLICT、QUOTE_CHANGED与IDEMPOTENCY_CONFLICT。字段限制由JSON Schema和Pydantic共同验证，金额差额与分段ETA由额外测试验证。

## 决策记录

- 创建请求沿用type，响应沿用order_type，避免现有设计和消费者字段不一致。
- 订单详情使用pickup_eta/service_eta明确分段，没有司机时pickup相关字段为null。
- actual_fare等账单字段只有冻结后才出现，fare_difference允许负数。
- 完整合同单独导出，不将规划路由混进运行Swagger。A01的公共错误模型以后可替换D01局部错误类型，但保持现有错误code/details/trace结构。
