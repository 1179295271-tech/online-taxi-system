# C01 司机与后台路由清单

来源：`docs/api/catalog.json` 中 backend_owner=C 的全部 33 个接口，以及 `docs/api/conventions.md`。当前只有 `GET /drivers/me`（partial，简化版 DriverInfo，C03 升级为 DriverProfileDTO）和 `GET /admin/overview`（implemented）已注册；其余为 planned，未实现前不得返回虚假成功。C01 确认下表“C01 契约”列给出的请求/响应类型。

## 司机业务接口

| API | 方法与路径 | 任务 | 状态 | C01 契约（请求 → 响应） |
| --- | --- | --- | --- | --- |
| API-014 | GET /drivers/me | C03 | partial | 无请求 → DriverProfileDTO（qualification_status/online/active_vehicle_id/vehicles/review_summary） |
| API-015 | POST /drivers/me/materials | C03 | planned | SubmitMaterialsRequest → QualificationSubmissionDTO（新建版本，返回 version_no 与 PENDING；201） |
| API-016 | GET /drivers/me/materials | C03 | planned | 查询参数 material_type/version 筛选 + 分页 → {items: QualificationSubmissionDTO[], page, page_size, total} |
| API-017 | POST /drivers/me/online | C04 | planned | OnlineRequest → OnlineStatusDTO |
| API-018 | GET /drivers/me/hall | C04 | planned | 服务端读取位置/车型；分页 page/page_size → {items: 可接订单摘要（C04 与 D 对齐 OrderDTO 摘要）, page, page_size, total} |
| API-019 | POST /drivers/me/locations | C05 | planned | LocationUploadRequest → LocationAcceptedDTO（201） |
| API-020 | GET /drivers/me/income | C06 | planned | 查询 from/to + 分页 → {items: 结算流水/冲正摘要（D 提供结算事实）, page, page_size, total} 与区间汇总 |
| API-040 | POST /tickets | C07 | planned | CreateTicketRequest → TicketDTO（201） |
| API-041 | GET /tickets | C07 | planned | order_id/ticket_type/status 筛选 + 分页 → {items: TicketDTO[], page, page_size, total} |
| API-074 | GET /tickets/{id} | C07 | planned | 无请求 → TicketDTO（含 events 与受控证据） |
| API-075 | POST /tickets/{id}/events | C07 | planned | AppendTicketEventRequest → TicketEventDTO |

## 后台管理接口

| API | 方法与路径 | 任务 | 状态 | C01 契约（请求 → 响应） |
| --- | --- | --- | --- | --- |
| API-042 | GET /admin/overview | C09 | implemented | 无请求 → Overview（passengers/drivers/online/orders） |
| API-043 | GET /admin/accounts | C03 | planned | 关键字/角色/状态筛选 + 分页 → 账户分页（C03 与 A01 对齐 AccountDTO） |
| API-044 | GET /admin/accounts/{id} | C03 | planned | 无请求 → 脱敏账户及审核状态（C03 与 A01 对齐） |
| API-045 | PATCH /admin/accounts/{id} | C03 | planned | status/reason（幂等键）→ 账户状态/审计号 |
| API-046 | GET /admin/qualifications | C03 | planned | material_type/status 筛选 + 分页（按司机实名、驾驶证和车辆材料区分）→ {items: QualificationSubmissionDTO[], page, page_size, total} |
| API-047 | POST /admin/qualifications | C03 | planned | QualificationReviewCommand（幂等键）→ QualificationReviewDTO |
| API-048 | GET /admin/vehicles | C08 | planned | 筛选 + 分页 → 车辆分页（vehicle_type_id/plate_no/approval_status/enabled） |
| API-049 | POST /admin/vehicles | C08 | planned | 登记车辆 → 车辆记录 |
| API-050 | PATCH /admin/vehicles/{id} | C08 | planned | 更新启停 → 车辆记录 |
| API-051 | GET /admin/vehicle-types | C08 | planned | 管理车型列表 → VehicleTypeDTO[] |
| API-052 | POST /admin/vehicle-types | C08 | planned | 新增车型 → VehicleTypeDTO |
| API-053 | PATCH /admin/vehicle-types/{id} | C08 | planned | 修改启停车型 → VehicleTypeDTO |
| API-054 | GET /admin/orders | C09 | planned | 时间/状态/异常筛选 + 分页 → 订单与日志（D 订单数据只读） |
| API-055 | POST /admin/tickets/{id}/resolve | C07 | planned | ResolveTicketRequest（幂等键）→ TicketDTO |
| API-056 | POST /admin/pricing-versions | C08 | planned | 发布计价版本 → 版本记录（D07 锁定引用） |
| API-057 | GET /admin/pricing-versions | C08 | planned | 查询计价版本 → 版本列表 |
| API-058 | POST /admin/promotions | C08 | planned | 发布优惠活动与版本 → 活动与版本 |
| API-059 | GET /admin/promotions | C08 | planned | 查询活动核销 → 活动与核销计数 |
| API-060 | GET /admin/reports | C09 | planned | range/type → 报表数据 |
| API-073 | GET /admin/tickets | C07 | planned | ticket_type/status/order_id 筛选 + 分页 → {items: TicketDTO[], page, page_size, total} |

## 公开/半公开目录接口（归 C）

| API | 方法与路径 | 任务 | 状态 | C01 契约（请求 → 响应） |
| --- | --- | --- | --- | --- |
| API-065 | GET /vehicle-types | C02 | planned | 无/启用状态过滤 → VehicleTypeDTO[]（已登录司乘可读） |
| API-066 | GET /promotions | C08 | planned | vehicle_type_id/预计原价/出发时刻 → 可选优惠与条件（PromotionSnapshot 只读；建单仍由 D 复核） |

## 分页与筛选约定（C01 确认）

- 统一 query：`page`（≥1，默认 1）、`page_size`（1–100，默认 20）；响应 `{"items": [...], "page": 1, "page_size": 20, "total": 0}`，空结果 `items=[]`、`total=0`。
- 非法 page/page_size、未知枚举筛选值返回 400/422 INVALID_ARGUMENT；权限不足 403；不存在 404 RESOURCE_NOT_FOUND；状态冲突返回 409 STATE_CONFLICT 并带当前 version/status。
- 鉴权：/drivers/me 系列由会话确认司机身份并查本人档案；/admin/* 要求 ADMIN；/tickets 与 /tickets/{id} 限相关司乘或 ADMIN，证据文件经 A 的私有文件授权读取。

## 写操作与幂等

- API-045（账户启停）、API-047（审核）、API-055（工单处置）、API-075（工单证据追加）带 Idempotency-Key；相同键相同内容重放结果，同键异内容 409 IDEMPOTENCY_CONFLICT（同 conventions.md）。
- 审核与工单处置用状态前置条件：审核比较 version_no + PENDING（QualificationReviewCommand.version_no）；工单处置比较 expected_status（ResolveTicketRequest.expected_status）。
- 岗位字段与身份取会话：司机/账户 ID 不从前端读取；上传位置仅在有效出车或履约关系下允许。
