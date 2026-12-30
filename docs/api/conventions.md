# 接口规范

完整规划见 catalog.md，当前实现见 openapi.json。本文将设计书第 3.5 节和接口目录中的规范补全项写入 Git。标为待开发的规则仍需要实现与测试，不能据此假定骨架已经支持。

## HTTP 与类型

统一前缀 /api/v1，JSON 使用 UTF-8，字段 snake_case。上传用 multipart/form-data，CSV/PDF 与受控图片下载返回对应二进制 Content-Type，不套 JSON 成功结构。内部 /internal/events 单独受服务凭据保护，不加公开前缀。

ID 为字符串，金额为十进制字符串，距离单位米、时长秒、评分范围 1–5。时刻带时区，例如 2027-01-02T08:00:00+08:00。显式 null 表示未确定，不用 0 冒充未知。分页 page 从 1 起，page_size 默认 20、最大 100，返回 items、page、page_size、total。

前端不可指定当前操作者身份、角色、应付金额或审核结果。服务端根据会话、规则和可信观测生成这些值。枚举与字段以已合入的 Pydantic 契约为准。

## 成功、失败与权限

创建资源使用 201，普通读取和命令使用 200。成功 JSON 为

```json
{"data":{"id":"20001","status":"DISPATCHING","version":1},"trace_id":"example"}
```

失败 JSON 为

```json
{"error":{"code":"STATE_CONFLICT","message":"订单状态已变化","details":{"status":"ACCEPTED","version":2},"trace_id":"example"}}
```

响应 X-Trace-Id 与正文 trace_id 一致，不回传密码、令牌摘要、堆栈和数据库连接串。已注册接口通过 ErrorResponse 声明对应的错误响应，422 的 details 列出出错字段位置。认证、短信与文件的调用样例见 [A01 联调契约](../development/a01-auth-contract.md)。

Authorization 使用 Bearer 访问凭据。所有受保护接口校验会话有效期、撤销、账户启停和角色，再校验账户、订单、文件、流水归属。管理接口必须 ADMIN。公开分享只提供有限脱敏视图。管理员不能通过公开注册接口创建。

| HTTP | 常用 code | 消费者行为 |
| --- | --- | --- |
| 400/422 | INVALID_ARGUMENT、INVALID_COORDINATE | 标出字段，保留可恢复输入 |
| 401 | INVALID_CREDENTIALS、SESSION_EXPIRED、SESSION_REVOKED | 提示或重新登录，不自动重放付款 |
| 403 | FORBIDDEN、OWNER_MISMATCH | 拒绝其他角色或他人资源 |
| 404 | RESOURCE_NOT_FOUND | 不暴露他人资源是否存在 |
| 409 | STATE_CONFLICT、DRIVER_BUSY、IDEMPOTENCY_CONFLICT | 展示当前状态、版本或重新确认 |
| 409 | QUOTE_CHANGED、PROMOTION_UNAVAILABLE | 展示新报价，要求确认 |
| 429 | SMS_RATE_LIMITED | 返回等待时间，限制发送入口 |
| 503 | DATABASE_UNAVAILABLE、PROVIDER_UNAVAILABLE、ROUTE_UNAVAILABLE、ETA_UNAVAILABLE | 显示影响和可用降级方式 |

## 幂等与并发

建单、接单、取消、到达、开始、结束、支付、退款等命令使用 Idempotency-Key，更新订单命令带 expected_version。一个用户的一次操作从点击到安全重试复用同一个键。完成后新的业务操作产生新键。

后端以操作者、操作与幂等键定位记录，并保存请求摘要。相同键相同内容返回原业务结果，原 trace 可按现有请求封装生成新追踪号。相同键不同内容返回 409。数据库唯一约束、行锁、条件更新共同确保占用和结算唯一，不能仅靠前端禁用按钮。

业务服务在事务中保存结果、状态日志和 Outbox。状态冲突返回当前 version。前端刷新权威快照后由用户确认是否重新操作。网络超时与渠道 UNKNOWN 不代表失败。

## 第一轮必须确定的数据结构

下表是 D01 负责提交 Pydantic schemas、成功和失败 fixture 的范围。其他成员在同一轮检查调用字段，完成后以生成类型开发。当前骨架的订单列表只有 OrderSummary，不能当成完整 OrderDTO。

| 数据结构 | 必须明确的字段 |
| --- | --- |
| PlaceDTO | name、node_id、longitude、latitude、coord_system，服务区域及节点确认 |
| RouteDTO | network_version、edge_ids、polyline、distance_m、source，允许零距离 |
| EtaDTO | duration_s、estimated_arrival_at、method、model_version、updated_at |
| FareDTO | base、distance、duration、discount、rounding_adjustment、total，均为金额字符串 |
| QuoteRequest | origin、destination、vehicle_type_id、departure_at、promotion_version_id |
| QuoteDTO | quote_id、expires_at、route、service_eta、fare、计价和优惠版本 |
| CreateOrderRequest | quote_id、type=IMMEDIATE/RESERVATION、appointment_at 可空 |
| OrderCommand | expected_version、reason 或 offer_id 等命令专有字段 |
| OrderDTO | id、order_no、order_type、status、display_status、version、预约和截止时刻、司机车辆脱敏信息、分段路线/ETA、预估/实际费用及差额、支付/评价状态、位置来源/更新时间 |
| LocationSample | longitude、latitude、coord_system、collected_at、source，载客样本序号由可信接收服务管理 |
| PaymentDTO | id、order_id、channel/provider、status、amount、渠道参数和更新时间 |
| TicketDTO | id、order_id、ticket_type、status、content、原始证据、受控处理结果 |
| AlgorithmRunDTO | id、type、dataset_version、config、status、metrics、产物版本 |

不得在消费者页面临时增加同义字段。UTC 与时区、金额小数位、null、枚举和来源由契约 fixture 验证。

## 外部与内部调用

高德显示和参考路线 source=AMAP，自主路线 source=SELF_DIJKSTRA。不能用高德参考耗时当实测时长。地图拒绝定位后允许搜索或预设选点，高德 Web 服务密钥留在后端。

短信绑定手机号、用途、挑战，5 分钟有效、60 秒发送间隔、一次消费。注册请求携带 challenge_id 以明确定位挑战，这是原设计字段简表的补全。TestSmsAdapter 和真实适配器共用验证服务，开发展示验证码只在测试配置。

支付适配器执行 initiate、query、verify_notification、refund、query_refund，返回统一可信结果。先验来源，再核对金额、订单和交易号。浏览器按钮不能直接确认成功。真实服务凭据缺失时测试适配器继续联调，最终验收方式仍需教师确认。

A06 提供 `/api/v1/ws` 与 `/internal/events`。连接后 5 秒内通过首帧鉴权，再订阅本人订单。生产环境使用 WSS。首次订阅和重连后按服务端提示查询订单详情。D10 负责 Outbox 扫描与重试，B09 负责页面订阅与断线期间每 3 秒轮询。位置每 5 秒上传，超过 15 秒标旧。消息示例与交接方式见 [A06 事件传输](../development/a06-event-transport.md)。

## 设计字段简表的补全处理

目录中的 contacts/files 资源 ID、地图与下拉目录接口、后台列表/单项路径及 WebSocket URL 是为开发补齐的建议，明确标为 proposed。先由各负责人在对应契约任务确认，再实现并更新目录。原有明确的路径保持设计约定。Dijkstra、ETA、批量匹配通过内部服务调用，不为每个函数额外暴露公开接口。
