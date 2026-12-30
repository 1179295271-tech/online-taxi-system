# B09 司乘共享跟踪组件与推送接入

任务 B09（组长安排 C 完成，原负责人 B）。对应 FR-07、FR-17。前置 B06、A06、D10 均已合入。消费 A06 的 `/api/v1/ws` 订阅协议与 D10 的 Outbox 发布（`order_changed` / `driver_position` / `payment_changed` / `resync_required`）。

## 交付内容

| 内容 | 位置 |
| --- | --- |
| 可复用订单订阅组件 `useOrderStream` | `frontend/src/composables/orderStream.ts` |
| 乘客订单详情接入（订阅 + 轮询回退 + 位置标旧） | `frontend/src/views/passenger/useOrderDetail.ts`、`Detail.vue`、`trip.ts`（`positionFreshness`） |
| 司机履约页复用同一组件 | `frontend/src/views/driver/useTrip.ts`、`Trip.vue` |
| 测试 | `frontend/src/composables/orderStream.test.ts`（12 项） |

## 协议与行为约定

- **连接**：同源 `ws(s)://<host>/api/v1/ws`（https→wss，开发代理已支持 ws）；连接打开后 5 秒内发 `{"type":"authenticate","access_token":…}`（令牌取会话凭据，不放 URL）；收到 `authenticated` 后发 `{"type":"subscribe_order","order_id":…}`；收到 `{"type":"subscribed","order_id":…}` 才视为已连接（`connected=true`）。
- **通知处理**：`resync_required` 直接触发快照重读；`order_changed` / `driver_position` / `payment_changed` 按 `event_key` 去重（同一订单保留最近 500 个键，重连后仍去重）；提示 `version` 低于当前展示订单版本时**丢弃（低版本事件丢弃）**；同版本的多条不同事件（如多次位置采样）仍触发刷新；未知类型或缺少 `event_key`/`version` 保守按 `resync_required` 处理；其它订单的消息忽略。
- **重连**：非阻断关闭（网络断开、1013 等）按 1/2/4/8/15 秒退避重连（订阅成功后计数重置），重连后重新鉴权订阅并收到 `resync_required` 触发快照；浏览器 `online` 事件立即重试。
- **授权与隐私**：关闭码 4401（鉴权失败/超时）→ `blocked=auth`、4403（角色/归属不符）→ `blocked=forbidden`、1008（协议/来源）→ `blocked=protocol`，停止重连；服务端只下发变更提示（不含坐标/金额载荷），页面收到提示后仍以本人会话读取 `GET /orders/{id}` 权威快照。
- **断线查询恢复**：`useOrderDetail` / `useTrip` 在 `connected=true` 时不再安排 3 秒轮询；断线（`connected` 变 false）立即刷新并恢复原有 3 秒轮询；重连并收到 resync 后回到推送驱动。无 WebSocket/location 环境或未登录时组件静默禁用（保持纯轮询）。
- **位置 15 秒过期标旧**：`positionFreshness(position_updated_at, now)` 以 15 秒为阈值；`Detail.vue` 每秒推进时钟，展示"位置有效 / 位置已过期（超过 15 秒未更新）"和"x 秒前"；位置来自快照 `position/position_source/position_updated_at`（D 在接驾/等候/载客期间按单提供）。
- **分段 ETA**：详情按段显示接驾 ETA（`pickup_eta`，不可用显示暂无）与送达 ETA（`service_eta`：来源/分钟/更新时间），随推送刷新同步更新。
- **本地联调**：按 D10 文档设置 `INTERNAL_EVENTS_TOKEN` 后运行 `python -m app.workers --publish-events --watch`，前后端同源即可收到真实推送。

## 验证

```sh
cd frontend && pnpm run test    # 17 files / 138 tests
cd frontend && pnpm run build   # vue-tsc + vite build
cd .. && python scripts/dev.py --check && python scripts/check_team_plan.py
```

- `orderStream.test.ts` 12 项：鉴权→订阅→resync 流程与 `connected` 时机；event_key 去重、低版本丢弃、同版本多次位置提示、未知类型→resync、他单消息忽略；1013 重连与订阅成功后重试计数重置；未订阅前 1/2/4 秒递增退避；4401/4403/1008 停止重连并标记；切换订单/清空/销毁生命周期；无浏览器环境或无令牌不连接；司机履约页接线（连上停轮询、事件触发刷新、断线回退轮询并重连）；无推送环境保持 3 秒轮询；`positionFreshness` 15 秒阈值。
- 未改后端与生成契约；无迁移。

## 待确认

- "95% 状态在 5 秒内可见" 需在真实页面 + D10 发布进程下测量（本任务交付组件与接入，以模拟 WebSocket 验证协议行为）。
- `driver_position` 事件不携带坐标，页面重读快照的 `position`；如需在地图上画司机标记需另行扩展 `TripMap`。

评审见 [PR #42](https://github.com/1179295271-tech/online-taxi-system/pull/42)，A06/D10 确认后把 B09 状态更新为 done。
