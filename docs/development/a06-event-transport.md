# A06 连接鉴权与推送传输

对应 FR-07、FR-28。依赖 A04 会话校验、D01 契约与 D03 的订单归属查询和 Outbox。B09/C06 消费通知，D10 负责提交后的事件扫描、发布、重试以及业务载荷。

## B、C 订阅与恢复

1. 通过现有登录接口取得 `access_token`。打开同源 `/api/v1/ws`，生产使用 WSS。URL 无查询参数。前端开发代理支持 WS，生产反向代理需支持 Upgrade，并正确传递可信 HTTPS 协议信息。浏览器 Origin 与 `WEB_ORIGIN` 一致。
2. 在 5 秒内发送第一条 JSON 文本消息 `{"type":"authenticate","access_token":"<本次登录令牌>"}`。收到 `{"type":"authenticated"}` 后发送 `{"type":"subscribe_order","order_id":"42"}`。每条连接跟踪一笔订单，再次订阅可切换。仅该订单的乘客和已分配司机可订阅。
3. 服务返回 `{"type":"subscribed","order_id":"42"}`，随后返回 `{"type":"resync_required","order_id":"42","version":2}`。此时重新 GET `/api/v1/orders/42` 取得完整快照。订阅已生效，读取快照期间收到的新通知也要处理。
4. 通知示例为 `{"type":"order_changed","order_id":"42","event_id":"18","event_key":"order:42:3:CANCEL","version":3}`。消息提示重新读取快照，不携带原始位置、证件、支付载荷或变更原因。支持 `driver_position`、`payment_changed`，未知类型或缺失版本会触发 `resync_required`。
5. 客户端按订单与事件键去重，丢弃低于已展示版本的旧状态。同一版本可以有多个不同位置或支付提示；并行请求以最新快照为准。断线期间每 3 秒读取订单详情。重新鉴权、订阅并取得快照后退出轮询。切换订单后只接受当前订单的响应。
6. 关闭码 4401 表示会话无效或首帧超时，4403 表示角色或归属不符，1008 表示消息格式错误，1013 表示数据库暂不可用。服务定期复核会话和归属，退出、停用或司机改派后即使客户端空闲也会关闭连接。

## D 发布已提交事件

API 及本机发布进程通过环境变量配置同一随机服务凭据 `INTERNAL_EVENTS_TOKEN`。默认留空，此时内部通知返回 503。仅允许直接从回环地址访问；对外代理禁止转发 `/internal/`，服务凭据只保存在后端。

```http
POST /internal/events
Authorization: Bearer <服务凭据>
Content-Type: application/json

{"event_id":"18","event_key":"order:42:3:CANCEL","order_id":"42"}
```

服务从共享数据库核对三项标识，只接受已经提交的 Outbox 记录。成功返回 `{"data":{"event_id":"18","delivery_id":"27"},"trace_id":"…"}`。同一事件重试返回同一回执。200 表示传输层已持久接收；订阅者离线也能成功。错误凭据 401、非本机或代理请求 403、记录不存在或标识不匹配 404、输入不合法 422、服务未配置或数据库暂不可用 503。

D10 应在业务事务提交后调用，收到成功回执再更新 Outbox 的发布状态。超时可按原三项标识重试。传输层只写 `event_delivery`，订单版本、状态、Outbox 的发布时间与重试次数由 D 维护。活动订单保留相关 Outbox 行供订阅连接读取。

## 多进程运行与验收

运行 `alembic upgrade head` 后，各 API 进程连接同一数据库。新表按订单和递增回执编号建立索引，每个订阅用独立游标读取本订单的新回执。InnoDB 按订单加锁后分配回执，使同一订单的提交顺序与游标顺序一致；SQLite 通过串行写入及唯一约束处理重试。首次订阅从当前游标开始，以权威快照恢复离线期间的进度。

在 backend 的虚拟环境执行 `python -m pytest -q tests/test_a06_events.py`。跨进程用例启动两个独立的 Uvicorn 服务，连接一端的 WebSocket，在另一端提交事件，再验证重复投递、迟到事件与断线重连。测试使用临时数据库和临时凭据。

A06 的 `a060001` 与 D04 的 `d040001` 由 `a060002` 汇合。已有任一分支数据库均可执行 `alembic upgrade head`。发布命令、重试与快照联调见 [D10 事件发布](d10-outbox.md)。B09 负责页面实时订阅。
