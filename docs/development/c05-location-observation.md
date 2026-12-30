# C05 位置接收与可信模拟观测

任务 C05（负责人 C，前置 C03、D01）。对应 FR-07、FR-17、FR-33。D04（PR #17，`af3eabd`）已合入 dev，C05 已切到真实的 `app.modules.order.observation.trip_observations` 并补联调测试。

## 交付内容

| 内容 | 位置 |
| --- | --- |
| `POST /api/v1/drivers/me/locations`（API-019） | backend/app/modules/driver/router.py、service.py（record_location） |
| 位置模拟器基础（沿折线等距、5 秒周期、source=SIMULATED） | backend/app/modules/driver/simulator.py |
| 测试（含真实 D04 观测服务联调） | backend/tests/test_c05_locations.py（3 项） |

## 行为约定

- 鉴权：司机本人（乘客 403）。
- 时间：`collected_at` 不能晚于服务器时间 5 秒以上，也不能早于 15 秒（旧时间 → 422 INVALID_OBSERVATION_TIME）。
- 坐标：`coord_system` 必须是 GCJ02（否则 422 INVALID_COORDINATE）；坐标范围由契约校验。
- 来源：`source` SIMULATED/REAL；生产环境拒绝 SIMULATED（422 INVALID_OBSERVATION_SOURCE）。
- 状态：未出车且无履约订单 → 409 DRIVER_OFFLINE。
- 去重：同一 `collected_at` 且坐标/坐标系/来源一致 → 重放上次结果（返回原 received_at，不覆盖）；同一采样时间不同内容 → 409 OBSERVATION_CONFLICT；`collected_at` 早于已接收最新位置 → 422 INVALID_OBSERVATION_TIME。每 5 秒采样周期内的重复重传因此不会累计两次。
- 每次接收更新 driver_location（每人一行最新位置；received_at 由服务器生成，`DriverLocationService.latest` 用它判定 15 秒过期）。
- IN_TRIP 观测转交：按锁序（账户→司机→车辆→订单）锁定；只有当前履约订单 `status = IN_TRIP` 时才把采样交给 D04 的 `trip_observations.record`。序号由服务器按 trip_sample 现有最大 seq 分配：同一采样重传复用原序号（D04 按其 input_digest 去重），新采样递增。receipt.quality 为 VALID → response ACCEPTED，否则 SUSPECT。非 IN_TRIP（接驾/到达/等待等）只更新最新位置、不调用 record、不累计任何载客里程。
- 接驾和开始前的等候不进入载客观测（D04 的 record 会拒绝 started_at 之前的采样）；客户端请求没有总里程/累计字段（契约 strict 拒绝多余字段）。

## 与 D04 的接口（已切真实服务，`af3eabd` 起）

- C05 直接调用 `app.modules.order.observation.trip_observations`（`order.ports.TripObservationPort`）：
  `record(db, order_id, driver_id, seq_no, position, *, trusted_cumulative_m=None) -> ObservationReceipt(seq_no, quality, cumulative_m, replayed)`；`position` 为 D01 `PositionDTO`（received_at 用服务器时间）。
- D04 的 `record` 在持锁事务内：首条 seq=0 须在 started_at 后 15 秒内形成基线，后续 seq 递增且间隔 ≤30 秒、速度合理；否则记 SUSPECT 并把订单 `billing_status` 置 `REVIEW_REQUIRED`、写业务事件。同一 seq 同内容重放原回执（replayed=True），不同内容 409 OBSERVATION_CONFLICT。
- 原先 D04 未合入时的懒加载替身钩子已改为直接返回真实服务（`driver/service.py` 的 `_trip_observations()` 保留，供 D04 联调测试核对 `is trip_observations`）；测试里的 `StubObservation` 已移除。

## 验证

```sh
cd backend && .venv/bin/python -m pytest tests/test_c05_locations.py -q   # 3 passed
.venv/bin/python -m app.export_api
cd ../frontend && pnpm run api
cd .. && python scripts/dev.py --check
```

- test_c05_locations.py：未出车/非法时间/坐标系/多余字段/权限；重传去重；同时间不同位置冲突；IN_TRIP 才转交观测（真实 TripObservationService：seq 0/1 基线 VALID、重传重放不重复累计、异常跳点 SUSPECT 且订单进入计费复核）；模拟器折线等距与 5 秒间隔。
- C05 未新增表或迁移（driver_location、trip_sample 为既有表）。

## 待确认

- `trusted_cumulative_m` 仅供 D04 的进程内可信模拟器使用；C05 HTTP 接口不暴露该字段（契约 strict 已保证）。

评审见 [PR #19](https://github.com/1179295271-tech/online-taxi-system/pull/19)；真实观测联调补丁见 [PR #24](https://github.com/1179295271-tech/online-taxi-system/pull/24)，D04 确认后把 C05 状态更新为 done。
