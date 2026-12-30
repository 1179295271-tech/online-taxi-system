# 外部服务

A 维护短信和支付渠道适配器，B 维护地图调用。D 负责支付确认及订单、收入和退款业务事务。服务端配置和本地渠道账本保存在版本库之外。

## A05 支付测试渠道

D05/D08 可从 `app.integrations.payment.adapter` 导入 `get_payment_port()`，按 [D01 PaymentPort](../modules/order/ports.py) 调用。以下示例在 backend 的项目虚拟环境、开发或测试环境运行。使用真实业务订单时，金额应取服务端锁定的应付金额。

```python
from app.integrations.payment.adapter import get_payment_port

port = get_payment_port()
started = port.initiate("DEMO-001", "27.60", "pay.demo.1", "TEST")
payment = port.query("pay.demo.1", started.result.provider_trade_no)
refund = port.refund(payment.provider_trade_no, "7.60", "refund.demo.1")
assert port.query_refund("refund.demo.1") == refund
```

| 情形 | 渠道行为 | 调用方处理 |
| --- | --- | --- |
| 相同请求键及参数重试 | 返回同一流水的当前状态 | 保留原键，支付键和退款键各自独立 |
| 同一键的订单、原流水或金额改变 | 返回 409 `IDEMPOTENCY_CONFLICT` | 核对请求 |
| 结果未知或响应超时 | `UNKNOWN` 可持续多次查询；`TIMEOUT` 模拟渠道已执行但首次响应丢失 | 按原键调用 query 或 query_refund，确认后再落账 |
| 多笔部分退款、并发退款 | 已确认、待处理及未知退款均占用可退额度；失败释放额度 | 每笔独立退款使用自己的稳定请求键 |
| 查无交易或交易号与请求键不符 | 返回 404 `RESOURCE_NOT_FOUND` | 核对原始请求键及渠道，勿据此确认收款或退款 |
| 渠道账本不可用 | 返回 503 `PROVIDER_UNAVAILABLE` | 恢复原账本后按原请求键查询 |

金额沿用 D01 的两位小数字符串，渠道支持 0.01 至 99999999.99 元。零元订单按 BR-10 由订单服务确认。调用方负责同一订单的支付尝试管理，以及渠道确认与业务落账的幂等性。

**场景测试。** 测试代码可创建 `TestPaymentAdapter(path, payment=Scenario.UNKNOWN, refund=Scenario.PENDING)`。两个场景参数独立，支持 SUCCESS、FAILURE、PENDING、UNKNOWN 和 TIMEOUT。PENDING、UNKNOWN 可用 `settle_payment(key, succeeded=True/False)` 或 `settle_refund(...)` 模拟渠道后续决定。终态不能反转。默认场景为模拟成功。

**通知核验。** 在测试进程调用 `body, headers = adapter.make_notification(key)`，把原始字节与请求头传给 `verify_notification(body, headers)`。适配器用本地渠道密钥核验原文，再核对请求键、交易号、订单号及金额，并返回账本中的当前结果。重复或迟到的通知可以安全重查。D05 仍须将结果与本地订单、金额和交易记录核对，并保证只入账一次。

**环境与恢复。** 测试账本默认位于仓库根目录 `.private-files/test-payment.db`，可通过 `TEST_PAYMENT_DB` 指定独立路径。开发进程重启后，使用同一路径可恢复交易、退款及通知核验密钥。每组自动测试使用临时文件。生产环境拒绝创建或使用此适配器，应用未注册模拟付款、签发通知及改变渠道结果的 HTTP 路由。真实支付渠道按同一 PaymentPort 接入，待选定服务商后单独验证。

在 backend 虚拟环境运行 `python -m pytest -q tests/test_a05_payment.py` 可复验渠道行为。
