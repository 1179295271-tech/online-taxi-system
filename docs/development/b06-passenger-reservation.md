# B06 预约用车、订单跟踪与恢复

任务 B06（组长安排 C 完成，原负责人 B）。对应 FR-06、FR-07、FR-08、FR-12。消费 D06（PR #29，`0448b87`）的预约建单、触发派单与拒单接口；司机侧接/拒指派界面由 D06 已在 `/driver` 工作台交付，本任务不重复实现。

## 交付内容

| 内容 | 位置 |
| --- | --- |
| 预约下单提交（类型、预约时刻、未决请求同键重试） | `frontend/src/views/passenger/useBooking.ts`、`Home.vue`（预约模式"预约叫车"按钮） |
| 预约报价续期保留预约时刻 | `frontend/src/views/passenger/useQuote.ts`（`renew` 保留出发时刻） |
| 订单详情：预约时刻/派单触发/最晚接单与待触发轮询 | `frontend/src/views/passenger/Detail.vue`、`useOrderDetail.ts`（SCHEDULED 加入轮询） |
| 预约历史筛选（用车类型） | `frontend/src/views/passenger/historyFilters.ts`、`History.vue` |
| 测试 | `frontend/src/views/passenger/b06.test.ts`（6 项） |

## 行为约定

- **预约下单**：预约模式下"获取正式报价"以所选北京时间 `YYYY-MM-DDTHH:mm` 作为 `departure_at`（+08:00），客户端先按 30 分钟后至 7 天内校验（`reservationMessage`）；确认报价后点"预约叫车" → `POST /orders` body `{quote_id, type:"RESERVATION", appointment_at}`（与报价 `departure_at` 一致），携稳定 `Idempotency-Key`。
- **断线重查不重复下单**：未决请求记录（报价编号、请求键、类型、预约时刻）写入 sessionStorage；结果未知（网络/5xx/REQUEST_IN_PROGRESS）保留原记录，重试沿用同一请求键与同一请求体；刷新页面后仍可"重试原请求"；成功后清空。
- **报价变化**：预约单遇到 `QUOTE_CHANGED` 时按原预约出发时刻重新询价（不改成当前时刻），并要求重新确认，不自动再次提交。
- **服务端拒绝**（`RESERVATION_CONFLICT`、`INVALID_APPOINTMENT_TIME` 等）：清空待确认、重置报价并展示服务端原因。
- **待触发轮询**：订单详情对 `SCHEDULED` 也按 3 秒轮询（页面隐藏暂停），到触发时刻自动变为等待接单；开始前可取消（取消接口 + `expected_version`）；取消后状态为 CANCELLED 并停止轮询，不再触发（服务端保证）。
- **时刻可读**：详情展示预约出发、开始派单（出发前 15 分钟）、最晚接单（出发后 10 分钟，来自订单 `dispatch_at` / `accept_deadline`），全部按北京时间显示；`SCHEDULED` 状态提示自动开始派单时刻。
- **预约历史**：历史行程新增"用车类型"筛选（全部 / 即时 / 预约，映射 `order_type`），与状态、日期筛选及分页一起保留在查询串；从详情返回时保留筛选条件。

## 验证

```sh
cd frontend && pnpm run test    # 8 files / 70 tests
cd frontend && pnpm run build   # vue-tsc + vite build
cd .. && python scripts/dev.py --check
python scripts/check_team_plan.py
```

- `b06.test.ts` 6 项：预约报价确认后以 RESERVATION + appointment_at 提交并清空状态；结果未知保留原键与预约时刻、刷新后同键重试；QUOTE_CHANGED 按原预约时刻重询并重新确认；服务端拒绝清空并提示原因；历史筛选 type 映射/查询串保留；SCHEDULED 每 3 秒轮询并可取消、取消后停止轮询。
- 未改后端、无迁移；OpenAPI 与生成类型无变化。

## 未完成 / 待确认

- 实时推送替代轮询（A06/D10）待后续任务；当前按 3 秒轮询恢复。
- 预约与即时全链路的浏览器演示（含 `python -m app.workers --scan-orders --watch` 每 2 秒扫描）由全组验收时联合演示。

评审见 [PR #31](https://github.com/1179295271-tech/online-taxi-system/pull/31)，待 B/D 确认后把 B06 状态更新为 done。
