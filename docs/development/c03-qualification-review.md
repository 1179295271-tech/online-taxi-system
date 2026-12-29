# C03 司机资质、车辆提交与后台审核

任务 C03（负责人 C，依赖 A03、C01、C02）。依据需求 V0.5 的 FR-13、FR-20、FR-21、FR-22 与 A03 交接约定（docs/development/a01-auth-contract.md「A03 本人资料与材料交接」）。

## 交付的接口

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/v1/drivers/me` | 升级 | 返回 C01 `DriverProfileDTO`：qualification_status、online、active_vehicle_id、vehicles、review_summary（最新 IDENTITY 版本摘要，待审时隐藏审核结论） |
| `/api/v1/drivers/me/materials` | POST | 司机提交 DRIVING / VEHICLE 材料；文件归属用 A03 `files.get_owned` 校验。VEHICLE 须带 vehicle{plate_no, vehicle_type_id}；新建或复用本人 Vehicle（PENDING）；车牌被他人占用返回 409 `PLATE_IN_USE`。IDENTITY 走 A03 的 POST /me/identity，此处返回 422 |
| `/api/v1/drivers/me/materials` | GET | 本人提交记录分页（page/page_size；筛选 material_type、status），含各版本与审核结论 |
| `/api/v1/admin/qualifications` | GET | 审核记录分页；筛选 material_type、status、role（区分乘客实名与司机资质）；按 id 倒序；待审记录隐去 reviewer/意见字段 |
| `/api/v1/admin/qualifications/{submission_id}/claim` | POST | 受理（catalog API-078）：PENDING 且最新版本上把 reviewer_id 记为当前审核员，之后才能按 A03 的 authorized_file 读取材料；他人已受理 409 `STATE_CONFLICT` |
| `/api/v1/admin/qualifications` | POST | 审核：`QualificationReviewCommand`（submission_id、version_no、decision、opinion）。必须是 latest、PENDING 且 version_no 一致，否则 409 `STATE_CONFLICT`（details 带当前 version_no/status）；REJECTED 必须 opinion（422）；司机 IDENTITY 通过前校验 IdentityDocument 含 portrait/driving/vehicle 文件（证据缺失 409）。写入 status/reviewer_id/reviewed_at/opinion，同步 user_account.identity_status；司机同步 driver_profile.qualification_status（非 APPROVED 时同时置 online=False）；VEHICLE 审核同步 vehicle.approval_status；写 audit_event |
| `/api/v1/admin/accounts` | GET | 账户分页；筛选 keyword（手机号/昵称模糊，转义通配符）、role、status；返回 `AccountDTO`（id/role/display_name/phone_masked/status/identity_status/created_at） |
| `/api/v1/admin/accounts/{id}` | GET | `AccountDetailDTO`：额外带 driver_id、qualification_status、online |
| `/api/v1/admin/accounts/{id}` | PATCH | 启停：{status: ACTIVE\|DISABLED, reason}；更新 status 且 session_version+1（A 的会话失效机制，旧会话立即 401 `SESSION_REVOKED`）；写 audit_event（USER_ACCOUNT / ACCOUNT_STATUS）；返回 account_id/status/audit_id |

## 资格服务（供 D）

`backend/app/modules/driver/service.py` 的 `driver_eligibility = DriverEligibilityService()` 实现 C01 `driver.ports.DriverEligibilityService`（即 D01 的 `DriverEligibilityPort`）：

- `inspect(db, EligibilityRequest) -> DriverEligibility`：只读，返回 eligible、vehicle_id、reason_codes（`EligibilityReason`：QUALIFICATION_INVALID、VEHICLE_UNAVAILABLE、DRIVER_OFFLINE、DRIVER_BUSY、PENDING_OFFER、RESERVATION_CONFLICT、LOCATION_STALE）。当前覆盖资质未通过、未出车、占用中、有效指派中、当班车辆/车型不符或未审核启用。
- `validate_locked` 与 inspect 同逻辑，约定调用方（D）已按锁顺序持有行锁。
- 预约区间冲突与位置 15 秒过期由 D09/C05 调用方判定，本服务暂不覆盖。

## 契约变更（C01 修订）

- `DriverProfileDTO`：去掉“非 PENDING 必须有 review_summary”的校验（历史/种子司机可无提交记录）。
- `QualificationReviewDTO`：`driver_qualification_status` 允许 null（乘客实名审核无司机档案）；新增 `identity_status`（可空）。
- 新增 `AccountDTO`、`AccountDetailDTO`、`AccountStatusChangeRequest`、`AccountStatusChangeResult`。
- 已重生成 docs/api/c01/contracts.openapi.json 与 frontend/src/types/c01.d.ts。

## 验证

- `cd backend && .venv/bin/python -m pytest tests/test_c03_qualification.py -q` → 8 passed：种子司机档案与角色守卫；司机实名审核全链路（列表→受理→审核→档案/me→审计）；驳回/版本冲突/缺 opinion；证据缺失不可通过；乘客实名审核；材料提交/车牌冲突/列表筛选；账户列表/详情/启停与会话失效；资格服务 inspect。
- `python scripts/dev.py --check`、`python scripts/check_team_plan.py` 通过。

## 待确认 / 后续

- D（D03/D04/D09）确认 `EligibilityReason` 原因码与 `validate_locked` 的锁前提；C04 出车接口调用 `driver_eligibility.inspect` 保证未审核司机不能出车。
- 幂等键：`POST /admin/qualifications`、`PATCH /admin/accounts/{id}` 的 Idempotency-Key 尚未接入（D01 的 replay 策略已就绪，留待统一接入）；当前靠状态前置条件（version_no / status）防重。
- 司机/后台的前端页面仍按原计划在后续任务中推进。

评审见 [PR #12](https://github.com/1179295271-tech/online-taxi-system/pull/12)，D/A 确认后把 C03 状态更新为 done。
