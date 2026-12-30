# D10 订单事件发布与断线恢复

对应 FR-07、FR-28、FR-29。订单状态、评价、支付结果及履约位置在各自业务事务中写入 Outbox。独立 worker 每两秒扫描已提交且到期的事件，按原事件编号、订单编号和事件键调用 A06 的 `POST /internal/events`。收到与事件编号匹配的成功回执后写入 `published_at`。收据表示 A06 已持久接收；离线用户可在重连后查询订单。

## 本机运行

1. 进入 `backend`，激活项目虚拟环境，在本机开发库执行 `python -m alembic upgrade head`。
2. 在本地 `backend/.env` 设置 `INTERNAL_EVENTS_TOKEN`。可以用 `python -c "import secrets; print(secrets.token_urlsafe(32))"` 生成随机值。API 与 worker 使用同一开发库和凭据。默认 API 端口是 8000，使用其他端口时相应设置 `INTERNAL_EVENTS_PORT`。
3. 启动或重启 API。在另一终端进入同一 `backend` 并运行 `python -m app.workers --publish-events --watch`。单次核验用 `python -m app.workers --publish-events --limit 20`。预约调度可在独立终端继续运行 `--scan-orders --watch`。
4. 乘客叫车，司机接单。worker 显示已确认的数量。可以用下面的专项测试自动建立订单、订阅真实 WebSocket、上报司机位置并核对乘客快照。测试使用临时库和临时服务凭据，无需手工准备订单。

```sh
python -m pytest -q tests/test_d10_outbox.py tests/test_a06_events.py
```

本地已用带待发订单事件的 SQLite 副本回退到 `d060001` 再升级，结构检查通过，原事件键保留；首次扫描确认一条，再次扫描为零。团队 MySQL 8.4 使用仓库 CI 的独立数据库验证迁移与并发。

合并迁移 `d100002` 同时接受 D08 的 `d080001` 和 D10 的 `d100001`。已从这两个版本分别升级到 head，回退至共同版本 `d060001` 后再次升级，两条路径的 Alembic 结构检查均通过。

## 发布与重试

业务提交和发布通过数据库隔离。HTTP 请求期间释放数据库连接，确认与延迟重试分别使用短事务。网络错误、错误凭据、非成功响应、无效或不匹配的回执均保留待发布行；到期按 2、4、8 秒递增退避，上限 60 秒。每次扫描按首次创建或重试到期时间排序。重启后沿用原重试时间，旧版待发数据随下轮扫描处理。若传输层已接收但 worker 丢失回执，重发得到同一收据。并发失败仅能修改自己读到的待发版本，迟到的失败不能撤销成功确认。

## 司乘跟踪交接

| 通知 | 页面收到后如何处理 |
| --- | --- |
| `order_changed` | 重新查询本人订单，展示接单、到达、开始、结束、取消等已提交状态。 |
| `driver_position` | 同一版本允许多次采样。按事件键区分，重新读取快照的 `position`、`position_source` 和 `position_updated_at`。只有本单接驾、等候及载客期间可读取该单采样。重复采样只产生一次通知。 |
| `payment_changed` | 重读订单及授权支付详情。支付处理中的不同事件可能共享同一订单版本。 |
| `resync_required` | 首次订阅、重连、计费复核等未单独识别的类型均重新读取权威快照。 |

B09/C06 按订单和 `event_key` 去重，忽略低于当前版本的消息，同版本的新事件可以触发刷新。WebSocket 只传变更提示。页面断线后每 3 秒查询当前活动订单，重连重新订阅并取快照。现有司乘页面的轮询用例及 A06 重连用例可独立复验；页面的 WebSocket 接入由 B09 联调。“95% 状态在 5 秒内可见”须在页面接入后按业务提交到页面可见的时间测量。
