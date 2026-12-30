# C08 计价、优惠与车辆完整后台

任务 C08（负责人 C，前置 C02、C03）。对应 FR-22、FR-25、FR-26 与 AC-08、AC-16。在 C02（车型目录 + 一套计价版本）与 C03（车辆提交与审核）基础上补齐平台配置后台：车型/车辆维护与启停、不可变计价版本发布与试算、优惠活动版本发布与乘客可用优惠目录。

## 交付内容

| 内容 | 位置 |
| --- | --- |
| 后台配置服务（车型/车辆/计价/优惠） | `backend/app/modules/admin/configuration.py` |
| 契约（C08 请求/响应 DTO） | `backend/app/modules/admin/schemas.py` |
| 路由（12 个操作，含新增 API-080 试算） | `backend/app/modules/admin/router.py`、`backend/app/main.py`（`promotion_router`） |
| `RuleCatalogService.promotion_version`（给 D02/D07 读取） | `backend/app/modules/admin/service.py` |
| 测试 | `backend/tests/test_c08_admin_catalog.py`（7 项） |

### 接口一览

| 接口 | 说明 |
| --- | --- |
| `GET /api/v1/admin/vehicle-types`（API-051） | 车型分页；筛选 `enabled`；按 id 升序 |
| `POST /api/v1/admin/vehicle-types`（API-052） | 新增车型 `{code, name}`；code 重复 409 `CODE_CONFLICT`；写审计（VEHICLE_TYPE/CREATE） |
| `PATCH /api/v1/admin/vehicle-types/{id}`（API-053） | 改 name / enabled，`reason` 必填；写审计；返回 `{vehicle_type, audit_id}` |
| `GET /api/v1/admin/vehicles`（API-048） | 车辆分页；筛选 driver_id、vehicle_type_id、approval_status、enabled、keyword（车牌模糊，转义通配符） |
| `POST /api/v1/admin/vehicles`（API-049） | 后台为司机登记车辆 `{driver_id, vehicle_type_id, plate_no, file_id, reason?}`；车牌重复 409 `PLATE_IN_USE`；材料须为司机本人的 VEHICLE 文件（否则 422）；创建 PENDING 车辆 + PENDING 的 VEHICLE 审核记录（version_no 递增），仍走 `POST /admin/qualifications` 审核；返回 `{vehicle, submission_id}` |
| `PATCH /api/v1/admin/vehicles/{id}`（API-050） | 改车牌/车型/启停，`reason` 必填；车牌重复 409 `PLATE_IN_USE`；变更车牌或车型 → 车辆回到 PENDING（原审核结论失效）；启用未通过审核车辆 409 `VEHICLE_NOT_APPROVED`；停用/变更使用中的车辆（司机在线且当班，或存在 ACCEPTED/ARRIVED/IN_TRIP 订单）409 `VEHICLE_IN_USE`；返回 `{vehicle, audit_id}` |
| `POST /api/v1/admin/pricing-versions`（API-056） | 发布不可变计价版本：车型/费率/生效区间；车型停用或不存在 422 `VEHICLE_TYPE_UNAVAILABLE`；与同车型既有版本时间重叠 409 `PRICING_OVERLAP`（details 带冲突版本）；`version_no` 自增；写审计（PRICING_RULE_VERSION/PUBLISH） |
| `POST /api/v1/admin/pricing-versions/trial`（API-080，新增） | 试算：费率 + 样例 distance_m/duration_s/discount → `FareDTO`；直接调用 `order.fare.FareService`，与报价/结算同一公式 |
| `GET /api/v1/admin/pricing-versions`（API-057） | 计价版本分页；筛选 vehicle_type_id、at（该时刻生效的版本：`effective_at ≤ at < expires_at`）；按车型、version_no 倒序 |
| `POST /api/v1/admin/promotions`（API-058） | 发布优惠活动或追加版本：新活动需 code/name/total_quota；对已有活动传 `promotion_id` 追加版本（code 不可改）；同活动版本有效期不可重叠 409 `PROMOTION_OVERLAP`；total_quota 不能低于 reserved+used 409 `QUOTA_BELOW_USAGE`；`enabled` 可切换启停；写审计（PROMOTION/PUBLISH）；返回活动 + 全部版本 + 额度使用 |
| `GET /api/v1/admin/promotions`（API-059） | 活动分页（`enabled` 筛选），含 reserved_count/used_count/remaining_quota 与各版本 |
| `GET /api/v1/promotions`（API-066，乘客本人） | 可用优惠目录：query `vehicle_type_id`、`fare`、`departure_at`（必填）；返回 enabled 活动、departure_at 落在有效期内、适用车型为空或匹配、`min_fare ≤ fare`、总额度与每人限次都有余量的版本；`remaining_uses = min(活动剩余总名额, 每人限次 − 本人已预留与核销)`；建单时仍由 D07 复核预留 |

## 行为约定

- **权限**：`/admin/*` 全部 ADMIN（非管理员 403）；`GET /promotions` 仅 PASSENGER（司机/管理员 403，未登录 401）。
- **金额与单位**：金额字段严格十进制字符串（起步费 2 位、含里程/含时长 3 位、单价 4 位）；不合法格式/负数/超范围 422。
- **调价不改历史**：计价版本只追加不修改；已有报价/订单按 `pricing_rule_id` 锁定旧版本（`pricing_version`），新版本只影响新报价。
- **重叠规则**：同车型计价版本区间 `[effective_at, expires_at)` 不可重叠（`expires_at` 空视为长期有效）；同活动优惠版本 `[valid_from, valid_until)` 不可重叠。
- **总额度 / 用户限次并发条件**：总额度与已预留/已核销计数在 `promotion`；核销由 D07 在锁内（锁顺序 账户→司机→车辆→订单→活动→用户额度→支付记录）增加，本模块调整 `total_quota` 时对活动行 `FOR UPDATE` 并拒绝低于 `reserved_count + used_count`；每人限次在 `promotion_version.per_user_limit`，跨版本共用 `promotion_quota(promotion_id, account_id)` 的 `reserved_count + used_count`，D07 串行校验；候选目录只读展示 `remaining_uses`，不代替 D07 预留。
- **司机车辆不可绕过审核**：后台登记车辆为 PENDING 并生成待审 VEHICLE 审核记录；PATCH 不能改 `approval_status`；未 APPROVED 不能启用；改车牌/车型后回到 PENDING；使用中的车辆不能停用或改牌/改车型。
- **车型停用**：`GET /vehicle-types` 不再返回；司机用该车型车辆出车与大厅资格判定失败（既有规则）；已发布版本与历史不变。
- **审计**：车型新增/更新、车辆登记/更新、计价发布、优惠发布均写 `audit_event`（actor 管理员、原新值、原因、trace_id）。
- **promotion_version 读取**：`rule_catalog.promotion_version(db, id)` 返回 C01 `PromotionSnapshot`（min_fare/discount_amount 为字符串金额），不存在抛 `admin.service.PromotionRuleUnavailable(LookupError)`。
- **幂等键**：POST/PATCH 仍沿用 C03 的状态/唯一约束防重（CODE_CONFLICT、PLATE_IN_USE、重叠、自增版本号等）；Idempotency-Key 统一接入仍待后续任务（同 C03 待确认）。

## 验证

```sh
cd backend && .venv/bin/python -m pytest tests/test_c08_admin_catalog.py -q   # 7 passed
.venv/bin/python -m app.export_api
cd ../frontend && pnpm run api
cd .. && python scripts/dev.py --check
```

- `test_c08_admin_catalog.py`：
  1. 车型后台新增/重复/非法代码/角色 403、改名与停用审计、公开目录隐藏、空更新 422、404；
  2. 试算 AC-15 样例 12km/28min 优惠 5 元 → 24.60；13km/32min → 27.60；默认优惠 0；非法精度/负金额 422；
  3. 计价版本发布（v1/v2/v3 自增）、重叠 409、区间非法 422、停用车型不可发布、列表筛选与 at、`pricing_at` 按时刻选版本、旧版本快照不变；
  4. 后台登记车辆（PENDING + 待审记录）、重复车牌/无效材料/他人材料/无司机 404、未审不可启用、审核通过后可启停并审计、换牌回到 PENDING、被占车牌 409、使用中 409 `VEHICLE_IN_USE`、列表筛选、司机档案同步；
  5. 优惠活动创建/追加版本/重叠 409/额度低于已用 409/启停、后台列表筛选与角色 403；
  6. 乘客可用优惠目录：门槛/时段/车型限制/每人限次（PromotionQuota reserved/used）/总额度用尽/参数校验/角色 401/403；
  7. `rule_catalog.promotion_version` 快照与 `PromotionRuleUnavailable`。
- 无新增表或迁移（vehicle_type、vehicle、pricing_rule_version、promotion、promotion_version、promotion_quota 均为既有表）。

## 待确认

- D07：优惠预留/核销时对 promotion/promotion_quota 计数的并发条件确认（本模块文档：锁活动行、按 `reserved_count + used_count` 判断）；`promotion_version` 快照字段是否够用（当前 min_fare/discount_amount/per_user_limit/vehicle_type_id/valid_from/valid_until）。
- D02：报价的 `PROMOTION_UNAVAILABLE` 路径在 D07 接通后改为读 `rule_catalog.promotion_version` 并扣减优惠。
- Idempotency-Key 统一接入（C03 遗留）待后续任务。
- 后台页面（views/admin）仍按计划在 C09/C11/C90 推进，本任务仅后端接口与生成类型。

评审见 [PR #22](https://github.com/1179295271-tech/online-taxi-system/pull/22)，D07/D02 确认后把 C08 状态更新为 done。
