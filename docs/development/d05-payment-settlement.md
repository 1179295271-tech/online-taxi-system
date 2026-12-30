# D05 支付核实、原键恢复与唯一结算

分支 `feature/D05-payment-settlement` 从 `origin/dev af3eabd`（已合入 D04）开始，提交前合入 `a905742`，包含 A06、C08 和 C05 真实观测更新。对应 FR-09/18/28、BR-07/09/10/12/14，AC-06/08/16。后端实现和本地验证已完成，B05/C06 页面及消费方评审待完成，任务保留 `in_progress`。

评审入口：[PR #26](https://github.com/1179295271-tech/online-taxi-system/pull/26)，目标分支 `dev`。

## 可调用接口

| 接口（前缀 `/api/v1`） | 权限、输入与结果 |
| --- | --- |
| `POST /orders/{id}/payments` | 本订单乘客；`Idempotency-Key` 必填，body `{"channel":"TEST"}`；201 PaymentDTO。金额和业务单号仅取冻结账单，不接受浏览器提交 |
| `GET /payments/{id}` | 本订单乘客、履约司机或管理员；返回核实后的实时 PaymentDTO，未决支付会按原渠道请求键查询恢复 |
| `POST /payment-notifications/{provider}` | 不用乘客 Bearer；当前 provider=TEST，原始正文和唯一 `X-Test-Payment-Signature` 交 A05 核验，核实并应用后返回 `{"data":true,"trace_id":"..."}` |

仅 `WAIT_PAYMENT`、`billing_status=FROZEN` 且实际里程、时长、起止时刻、司机和费用明细完整的账单能新发起支付。已完成单重复新请求复用成功记录，不再次扣款。未冻结返回 BILL_NOT_FROZEN；已完成但丢失支付依据返回 PAYMENT_STATE_CONFLICT，不自动补扣。金额/单号/渠道/请求键/交易号不符返回 PAYMENT_MISMATCH。无权限对象统一 404，非乘客发起 403，未知渠道/多余字段/缺幂等键 422。实际外部支付渠道尚未配置，生产环境拒绝非零 TEST 支付，不能将本任务当作真实支付上线验收。

当前复用 A05 TestPaymentAdapter 的独立持久渠道账本，默认开发路径由 `TEST_PAYMENT_DB` 对应配置项 `settings.test_payment_db` 决定。默认结果为 SUCCESS，PENDING/UNKNOWN/FAILURE/TIMEOUT 由后端测试或可信测试驱动选择，不由浏览器选择。测试账本、签名密钥和本地数据库不进入 Git。

支付查询可能是 PROCESSING 或 UNKNOWN，均不代表失败，也不代表可换键再扣。前端显示“处理中/待核实”，继续 GET 支付详情。渠道明确 FAILED 后，新的用户操作才可创建新支付尝试；失败历史保留，不覆盖原记录。

## 三阶段事务与恢复

1. **保存意图。** 以账户、固定 action=`payment.initiate`、HTTP 幂等键争取执行权，保存规范摘要（包含目标订单和已验证请求）。按账户 ID 排序 → 司机 → 车辆 → 订单 → 活动 → 用户额度 → 支付记录加锁，复核归属、冻结账单及优惠占用。同单存在 CREATED/PROCESSING/UNKNOWN/SUCCEEDED 时复用原记录；否则创建新的 PaymentRecord，随机生成稳定的 `pay.<uuid>` 渠道请求键。把 payment_id 关联到请求记录并 commit，再允许访问渠道。
2. **访问渠道。** 不持有业务事务或行锁时查询原渠道键；若渠道明确返回找不到且本地尚无渠道交易号，按相同已持久化渠道键调用幂等 initiate。网络超时/渠道存储不可用时保留 UNKNOWN，不丢弃原键；无论前端多少次请求，均不生成第二个在途扣款键。
3. **核实入账。** 短事务按同一锁序重读账单和支付，核对可信结果的 provider、request_key、order_no、amount、provider_trade_no。只有 SUCCEEDED 进入 COMPLETED，推进订单版本、保存 paid_at 和渠道确认时刻、创建一笔 INCOME、核销既有优惠预留、状态日志、payment_changed/order_changed Outbox 同事务提交。成功收款唯一索引与 INCOME 引用唯一索引共同兜底。

同 HTTP 键同内容完成后重放最初保存的状态码与 PaymentDTO，trace 使用当前请求。原响应可能为 UNKNOWN；即使随后核实成功，同键 POST 仍重放原响应，GET 才是实时快照。异内容/异目标复用同键 409 IDEMPOTENCY_CONFLICT。数据库中的 PROCESSING 请求带 payment_id，可从崩溃处恢复，不把“执行中”误作“支付成功”。

渠道已经成功而本地提交失败时，渠道账本不会因本地 rollback 撤销；本地仍保留已提交的支付意图，下一次同键 POST、授权 GET、可信通知或 worker 根据原渠道键再次核实，只入账一次。通知校验在业务锁前完成，正文最大 8192 字节，拒绝重复签名头、伪造签名、篡改内容及未知渠道。签名算法与渠道账本由 A05 负责，D05 不接受浏览器直接传 SUCCEEDED。

重复/迟到通知不能把成功降回失败或处理中。已终结 FAILED 收到相反结果时返回 PAYMENT_STATE_CONFLICT 供核查，不冒然与后来重试支付合并。任何金额或引用不匹配都不更新订单、收入或优惠；保留支付意图用于后续权威查询。

## 零元与优惠边界

零元冻结账单使用 `provider=INTERNAL`、`provider_trade_no=ZERO-<payment_id>`，不调用渠道；仍创建唯一成功支付、COMPLETED、INCOME=0.00、日志和 Outbox，金额来源与核对路径相同，可追踪。客户端仍调用统一 `POST payments`，不能指定 INTERNAL 金额或直接确认。

D07 负责报价/建单预留、取消释放、结束门槛复核。D05 消费已持久化的 `promotion_hold(RESERVED)` 与 `promotion_quota`，成功时一次执行 reserved_count−1、used_count+1、hold→CONSUMED；失败/UNKNOWN 保留预留。已经因结束复核释放且折扣为零的 hold 不再核销；缺失预留、版本/账户不一致或计数不足返回 PROMOTION_STATE_CONFLICT。C08 只发布活动/版本，当前普通 D03/D04 尚不创建优惠单；优惠测试从 D07 持久边界构造合成预留，不声称优惠页面与预留全链路已实现。

## B05、C06 和 A06 交接

- 前端 `src/api/order.ts` 增加 `createPayment(orderId, body, key)`、`getPayment(paymentId)`，复用 http.ts 和生成类型。用户一次支付从点击到安全重试复用同键，不因超时自动生成新键。调用层不伪造成功、不自动重试扣款。B05 展示冻结金额、支付状态并在成功后刷新订单。
- `settlement_entry` 的 `entry_type=INCOME`、reference_id=payment_record.id 表示一次正常入账，金额为本单实际实收；D05 未新增平台抽成规则。C06 收入页从已结算事实读取；收入 HTTP 入口归 C09，见原计划。退款冲正留 D08，不覆盖原 INCOME。
- `payment_changed` Outbox 含 payment_id/order_id/status/updated_at/订单 version，A06 传输只发授权提示，页面收到后查询快照。D05 只持久化事件，自动发布仍由 D10 负责；不能把 Outbox 存在当作已推送。

## 后台恢复命令

在 backend 项目环境执行：

```sh
python -m app.workers --reconcile-payments --limit 100
```

这是一次有界扫描，按更新时间和 ID 处理 CREATED/PROCESSING/UNKNOWN，逐条使用原渠道键调用同一 reconcile；已终态不重复处理。单条业务冲突输出 payment_id 和 review_code 后继续，其余异常让进程报错供排查。不输出渠道签名、密钥或完整渠道原始载荷。limit 范围 1–1000，默认 100。尚未注册周期调度，由后续部署配置负责；不带参数仍检查版本并提示可用命令。

## 迁移和验证

新增 `d050001`（接 d040001）给 payment_record 增加 updated_at、payment_parameters_json、last_error；已有支付更新时间按 confirmed_at/created_at 回填。合入 A06 后新增 `d050002` 汇合 d050001 与 a060002，保留已发布迁移历史，不改写 A06 或 D04 revision。当前单 head，40 张业务表、344 列。

验证包括：

- `python scripts/dev.py --check`：同步 A06/C08/C05 后后端 427 项、前端 53 项通过；Ruff、Prettier、TypeScript、Vite 生产构建通过。
- D05 HTTP/服务测试 24 项：成功、失败、在途/UNKNOWN、超时后查询、伪造/重复/超大通知、金额/引用不符、归属/角色、零元、外部成功本地失败、渠道调用无业务事务、优惠核销及回滚、worker 恢复和核查结果。
- 独立临时 MySQL 8.4.0 共 14 项通过：包含 D03/D04/A06 回归，以及 D05 50 同键支付返回同一结果、50 不同键只保留一笔在途支付、50 重复通知一次入账、外部成功本地回滚后 20 并发恢复、20 并发零元一次确认、50 通知只核销一次优惠。核对记录数、订单版本、状态日志、支付事件和额度。
- SQLite/MySQL 均验证 upgrade、Alembic check、回退后再升级和回退到 base；CI 增加 D05 单步迁移往返及上述 MySQL 并发目录。测试使用临时支付渠道账本与临时数据库，不连接真实渠道或共享业务库。
- OpenAPI 与 TypeScript 从合并后源码生成，保留 A06、C08、C05、D04 及 D05 接口，接口目录/任务 JSON 与生成文档同次更新。

复现 MySQL 只在独立测试库设置 `DATABASE_URL` 与 `APP_ENV=test` 后，运行 `python -m pytest mysql_tests -q`。不要把并发夹具指向共享开发库。真实支付渠道、B05 支付页面、C06 收入展示、D07 优惠预留和 D10 事件发布仍按原任务推进。
