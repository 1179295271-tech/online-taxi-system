# C04 出收车、接单大厅与接单页面

任务 C04（负责人 C，前置 C03、D03）。对应 FR-14、FR-15、FR-16；接单与拒绝的写操作由 D（D03 的 accept、D06 的 reject）提供，C 只做司机侧出收车、可抢订单大厅与页面入口。

## 交付内容

| 内容 | 位置 |
| --- | --- |
| 出收车 `POST /api/v1/drivers/me/online`（API-017） | `backend/app/modules/driver/service.py`（set_online）、`driver/router.py` |
| 接单大厅 `GET /api/v1/drivers/me/hall`（API-018） | `driver/service.py`（hall）、`driver/schemas.py`（HallOrderSummary） |
| 最新位置服务（C01 `driver.ports.LocationService` 实现） | `driver/service.py`（DriverLocationService / driver_locations，15 秒过期） |
| 司机工作台页面：出车/收车、听单大厅、抢单按钮 | `frontend/src/views/driver/Home.vue`、`frontend/src/api/driver.ts` |
| 测试 | `backend/tests/test_c04_online_hall.py`（3 项） |

## 行为约定

- **出车**：需要司机 `qualification_status = APPROVED`，当班车辆须为本人所有、`enabled`、`approval_status = APPROVED` 且车型启用；否则返回 409 `DRIVER_INELIGIBLE`（`details.reason_codes`：`QUALIFICATION_INVALID` / `VEHICLE_UNAVAILABLE`）。开新班次写入 `driver_shift`（`online_at` 起，`offline_at` 为空）；同车重复出车返回当前状态不新增班次。
- **收车**：关闭当前班次（`offline_at`），清空 `active_vehicle_id`；执行中订单占用（`busy_order_id`）存在时返回 409 `DRIVER_BUSY` 不允许切换；重复收车幂等。
- **接单大厅**：司机须已出车、资质与车辆有效且无占用，否则 409 `DRIVER_INELIGIBLE`（`reason_codes` 可含 `DRIVER_OFFLINE`、`QUALIFICATION_INVALID`、`VEHICLE_UNAVAILABLE`、`DRIVER_BUSY`）。位置快照缺失或 `driver_location.received_at` 超过 15 秒视为过期，返回 409 `LOCATION_STALE`（C05 提供位置上报后再联调）。
- **可抢订单范围**（与 D03 accept 复核同规则）：`status = DISPATCHING`、`accept_deadline > now`、`vehicle_type_id` 等于当班车辆车型、乘客账户 `ACTIVE`；按 `accept_deadline` 升序、`id` 升序分页。分页默认 `page=1,page_size=20`，最大 100。
- **HallOrderSummary** 字段：`id/order_no/status/version/vehicle_type_id/origin/destination/appointment_at/accept_deadline/created_at/estimated_fare`。抢单时把 `id` 与 `version` 作为 `POST /orders/{id}/accept` 的 `expected_version`，冲突后重新拉大厅刷新最新状态。
- **前端**：Home.vue 出车按钮（选择当班车辆）、听单大厅列表、抢单按钮（调用 D03 accept，复用 `crypto.randomUUID()` 作 Idempotency-Key）。拒单入口待 D06 的 `POST /offers/{id}/reject` 合入后补充。

## 验证

```sh
cd backend && .venv/bin/python -m pytest tests/test_c04_online_hall.py -q   # 3 passed
.venv/bin/python -m app.export_api    # docs/api/openapi.json
cd ../frontend && pnpm run api        # src/types/api.d.ts
cd .. && python scripts/dev.py --check
```

- `test_c04_online_hall.py`：出车/收车生命周期与班次记录、重复出车与重复收车幂等；未审核/车辆停用或未审核/不存在车辆/角色校验/契约校验；大厅要求已出车、位置缺失或过期拒绝、可抢订单字段、其它车型或超过期限/占用时过滤、乘客角色 403、分页参数校验。
- C04 未新增表或迁移（driver_shift、driver_location 为既有表）。

## 待确认

- D03/D06：大厅过滤与 accept 复核的字段口径（vehicle_type_id、accept_deadline、乘客 ACTIVE）是否一致；`POST /offers/{id}/reject` 合入后补前端拒单按钮与测试。
- C05：位置上报（`POST /drivers/me/locations`）合入后联调 `LOCATION_STALE` 真实流程；当前测试直接写 driver_location 行。

评审见 [PR #18](https://github.com/1179295271-tech/online-taxi-system/pull/18)，D03/D06 确认后把 C04 状态更新为 done。
