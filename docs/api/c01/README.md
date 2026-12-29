# C01 司机与管理端边界和审核契约交付

此目录为 C 成员交付给 A/B/D 的第一轮契约，依据团队接口规范及设计书 V0.3。分支 feature/C01-driver-admin-contract 从 dev 的 4193790 创建。当前完成数据结构、样例、服务 Protocol 和路由清单，业务 API 仍由 C02–C09 后续实现。

## 从哪里开始

| 内容 | 文件 |
| --- | --- |
| 数据模型 | backend/app/modules/driver/schemas.py、admin/schemas.py |
| 资格/位置/规则目录/工单服务协议 | backend/app/modules/driver/ports.py、admin/ports.py |
| 请求/响应样例及清单 | 本目录 fixtures/manifest.json |
| 可读取的契约 schema | contracts.openapi.json |
| 前端契约类型 | frontend/src/types/c01.d.ts |
| 司机/后台路由清单 | [routes.md](routes.md) |
| 数据库迁移协调方式 | [migration-coordination.md](migration-coordination.md) |
| 交接与待确认事项 | [handoff.md](handoff.md) |

本页代码路径均相对仓库根目录。contracts.openapi.json 的 paths 为空，仅提供 schema，不作为后端 Swagger 的已实现 API。docs/api/openapi.json 和 frontend/src/types/api.d.ts 继续描述实际运行接口。现有 GET /drivers/me 的 DriverInfo 保持兼容，C03 升级为 DriverProfileDTO。

前端可直接引用类型，例如

```typescript
import type { components } from "../../types/c01";
type Ticket = components["schemas"]["TicketDTO"];
type SubmitMaterials = components["schemas"]["SubmitMaterialsRequest"];
```

样例中的账户、订单、文件均为固定测试数据。A/B/D 可以按 fixtures 做测试替身，替换为正式接口时保持结构一致。fixtures/manifest.json 中 model 名与 CONTRACTS 一致。

## 验证和生成

在 backend 的项目虚拟环境运行

```sh
python -m pytest tests/test_c01_contracts.py
python -m app.export_c01
```

在 frontend 运行

```sh
pnpm run api:c01
```

根目录 python scripts/dev.py --check 同样执行相关后端测试。导出产物必须与 Python 源码同次提交，CI 检查重复生成无差异。C01 没有新增数据库表、迁移或虚假成功路由。

## 字段约定

- 枚举沿用设计书 3.3 的取值：材料类型 `IDENTITY/DRIVING/VEHICLE`；资质状态、审核状态和车辆审核状态共用 `PENDING/APPROVED/REJECTED`（ReviewStatus）；工单类型 `COMPLAINT/NO_SHOW/APPEAL/TERMINATE`；工单状态 `OPEN/PROCESSING/RESOLVED`。
- 司机 ID 与账户 ID 区分：`driver_id` 是 driver_profile.id，`account_id` 是 user_account.id；/drivers/me 系列从会话取账户身份，不接收前端传入的 driver/account id。资质提交记录记 account_id 和可空的 vehicle_id。
- 提交材料：`material_type=VEHICLE` 时必须带 `vehicle{plate_no, vehicle_type_id}`，其余类型 vehicle 必须为 null；退回（REJECTED）必须填写 opinion；PENDING 的提交记录不带 reviewer、reviewed_at、opinion。
- 审核命令 `QualificationReviewCommand` 含 submission_id、version_no、decision（APPROVED/REJECTED）和 opinion；只有当前 version_no 与 PENDING 状态仍成立才允许决策，否则 409 STATE_CONFLICT 返回当前 version_no/status。material_type=VEHICLE 审核结果同时带 vehicle_approval_status。
- 出车 `OnlineRequest`：online=true 必须带 vehicle_id（本人已审核启用车辆）；online=false 不带 vehicle_id。状态返回 `OnlineStatusDTO`（online、active_vehicle_id、online_at、eligible_until）。
- 位置上传沿用 D01 的 PointDTO/PositionSource：longitude、latitude、coord_system（GCJ02/WGS84）、collected_at（带时区）、source（REAL/SIMULATED）；回执 LocationAcceptedDTO 含 received_at 与 status（ACCEPTED/SUSPECT）。
- 工单：service_ticket 表无 version 列，处置并发采用 `expected_status` 条件更新加 Idempotency-Key；expected_status 必须是 OPEN 或 PROCESSING，已结单 RESOLVED 不得再次处置。create/append/resolve 之外的 CREATED/RESOLVED 事件不允许由追加接口伪造。工单保留原始内容与证据，处置结果记 result + handler_id。
- 规则目录：`VehicleTypeDTO` 只列启用车型；`PromotionSnapshot` 是只读优惠版本（min_fare、discount_amount、per_user_limit、vehicle_type_id、valid_from、valid_until），名额预留、锁定和核销始终由 D 执行。
- 分页契约（C01 确认）：列表接口统一 query 参数 page（≥1，默认1）、page_size（1–100，默认20）；响应 `{items, page, page_size, total}`，空结果 items=[]、total=0，与 docs/api/conventions.md 一致。

## 本次范围和确认状态

C01 代码与测试交付后进入 A/B/D 待确认状态。尚无其他组员的实际评审结论，不在任务表中宣称已完成全组认可。与 A01 的私有材料授权（PrivateFileService.get_owned/open_authorized）、与 D01 的资格/规则/位置服务端口确认后，更新 C01 状态为 done 并记录 PR。

C01 的 schema 校验不代替服务层：实际业务 API 还要做角色与归属、状态机、重复提交的版本规则与审计写入，由 C03/C04/C05/C07 实现。

## 本次验证结果

完整检查通过：后端 pytest 194 项（C01 新增 74 项），前端 prettier 格式、vitest、vue-tsc 与生产构建通过；`scripts/check_team_plan.py` 与 `scripts/test_team_plan.py` 通过。21 份样例按契约校验，`export_c01` 与 `pnpm run api:c01` 可重复生成。C01 无新增表、迁移或虚假成功路由。评审见[PR #8](https://github.com/1179295271-tech/online-taxi-system/pull/8)，A/B/D 确认后把 C01 状态更新为 done。
