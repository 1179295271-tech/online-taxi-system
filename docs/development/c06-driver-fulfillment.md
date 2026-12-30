# C06 履约导航、司机评价与收入页

任务 C06（负责人 C，前置 C04、D04）。对应 FR-07、FR-17、FR-18、FR-19。本轮交付司机履约页面（接驾/送达地图、到达/开始/结束按钮、实际观测与预估分开显示）；`GET /drivers/me/income`（API-020，消费 D05 结算流水）与评价查询（B07 提供的服务）待提供方任务合入后补齐，不阻塞履约页面。

## 交付内容

| 内容 | 位置 |
| --- | --- |
| 司机履约组合式 `useTrip` | `frontend/src/views/driver/useTrip.ts` |
| 司机履约页 `Trip.vue` | `frontend/src/views/driver/Trip.vue` |
| 工作台入口 | `frontend/src/views/driver/Home.vue`（抢单成功跳转 `/driver/trip`；"进行中的行程"链接） |
| 路由与权限 | `frontend/src/router/index.ts`（`/driver/trip`）、`router/access.ts`（仅 DRIVER） |
| 测试 | `frontend/src/views/driver/c06.test.ts`（8 项）、`router/access.test.ts`（+1 项） |
| 复用 | `src/api/order.ts` 的 `arriveOrder/startOrder/endOrder/getOrder/listOrders`（D04/D03 已提供）、`TripMap` 组件（B03） |

## 行为约定

- **当前行程**：司机进入 `/driver/trip` 时取本人最近订单列表（`page_size=20`），选择状态在 `ACCEPTED/ARRIVED/IN_TRIP/WAIT_PAYMENT` 的第一条并读取详情；没有则显示"暂无进行中的订单"。
- **只有本人订单**：`getOrder`/`listOrders` 按司机身份过滤（D03 `owned`）；401/403/404 时清空订单并停止轮询，页面提示"订单不存在或无权操作"。
- **按钮与 D04 命令**：ACCEPTED → 到达上车点（`POST /orders/{id}/arrive`）；ARRIVED → 开始载客（`/start`）；IN_TRIP → 结束载客（`/end`）。命令体只发送 `{expected_version: 当前版本}`；版本取最近一次服务端响应；不提交金额/时间/里程。
- **幂等键**：同一操作、同一版本的结果未知（网络/5xx/REQUEST_IN_PROGRESS）重试沿用原请求键；成功或版本冲突（STATE_CONFLICT）后换新键；服务端 409 版本冲突后自动刷新并提示重新核对。
- **结束返回 200 仍需看 status / billing_status**：`REVIEW_REQUIRED` 时订单保持 `IN_TRIP` 并显示核查原因（`billing_review_reason`）与提示；`FROZEN/WAIT_PAYMENT` 提示账单已冻结等待乘客支付。
- **实际观测与预估分开**：预估区显示下单锁定预估费 `estimated_fare` 与送达 ETA（来源/分钟/更新时刻）；实际观测区显示 `actual_distance_m/actual_duration_s/actual_fare/fare_difference` 与 `observation_source`（SIMULATED→模拟观测，REAL→设备定位观测）。
- **轮询**：订单未完成/未取消时每 3 秒刷新；页面隐藏暂停、恢复可见立即刷新；网络失败保留上次快照并提示。
- **地图**：复用 `TripMap`（origin/destination/`service_route.polyline`，仅 GCJ02）；标注路线来源（自主规划/高德参考）与距离。
- **权限**：`/driver/trip` 仅 DRIVER 可进入（`access.ts`）；其他角色被重定向到各自首页。

## 未完成（待提供方任务）

- `GET /drivers/me/income`（API-020）：依赖 D05 结算流水（settlement_entry）合入后实现收入汇总/流水/冲正分页并补收入页。
- 评价查询：`GET /drivers/me/reviews`（API-021，B07 提供）合入后接司机评价页。
- 司机端位置上报（C05 的 `POST /drivers/me/locations` 已有接口）与导航提示可在此后收尾时接入。

## 验证

```sh
cd frontend && pnpm run test    # 7 files / 59 tests
cd frontend && pnpm run build   # vue-tsc + vite build
cd .. && python scripts/dev.py --check
```

- `c06.test.ts` 8 项：未登录不加载；只取进行中订单（无则不清详情）；到达/开始/结束按服务端版本推进且新操作新键；结束 `REVIEW_REQUIRED` 保留 IN_TRIP 并提示；结果未知沿用原键、冲突刷新后新键；每 3 秒轮询且 401/403/404 后停止；隐藏暂停/可见恢复。
- `access.test.ts`：`/driver/trip` 仅 DRIVER。
- 后端无改动、无迁移。

评审见 [PR #27](https://github.com/1179295271-tech/online-taxi-system/pull/27)，D04/B05 确认后把 C06 状态更新为 done（收入/评价部分待 D05/B07）。
