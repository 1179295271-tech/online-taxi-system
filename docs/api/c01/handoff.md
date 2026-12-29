# C01 交接清单

| 接收成员 | 可以立即使用的交付 | 需要回复确认的事项 |
| --- | --- | --- |
| A / A01 | 材料与证据 file_id 引用（submit-materials、qualification_submission、ticket evidence）、审核与启停审计字段 | PrivateFileService.get_owned/open_authorized 签名与用途枚举；账户启停（C03）调用 A 的会话版本失效机制 |
| B / B01 | DriverProfileDTO、TicketDTO、CreateTicketRequest、AppendTicketEventRequest、TicketEventDTO 与样例 | 乘客工单页面（B08）字段与证据 file_id 用法；工单列表分页约定 |
| D / D01 | `EligibilityReason` 拒绝原因码；DriverEligibilityService/LocationService 协议；RuleCatalogService 与 PromotionSnapshot；TicketService 协议 | 确认 order.ports 的 DriverEligibility/Location/RuleCatalog 契约；司机ID=`driver_profile.id`、account_id 属账户；busy_order_id / pending_offer_id 与订单状态写入归 D |
| D / D02–D09 | fixtures 可做测试替身 | 报价/派单需要的资格原因码与规则快照字段 |
| C / C02–C11 | schemas、ports、fixtures、tests、routes.md、migration-coordination.md | 分阶段实现服务/路由/迁移，不重复另起同义字段 |

当前交付标记为 implemented-contracts-pending-team-review。测试成功不等于 A/B/D 已认可，任务表保留 in_progress。组员可在 C01 PR 逐项留言确认。

## 服务责任与写入边界

- `DriverEligibilityService.inspect / validate_locked` 由 C 实现、D 调用，只读校验资格、车辆、出车状态、司机占用与预约冲突；不写订单、不改占用。`validate_locked` 假定调用方已按设计书锁顺序（账户→司机→车辆→订单→活动→用户额度→支付记录）持有行锁（D 负责加锁与提交）。
- 司机忙碌占用 `busy_order_id`、有效指派 `pending_offer_id`、订单状态与状态日志的写入归 D（D03/D04/D06/D09）。C 的接单页面与后台页面通过 D 的命令接口发起，不能在 C 的模块里直接改订单。
- C 的资质、出车、规则配置服务只提交自身业务事务；若更新影响正在执行的订单、司机占用或退款，调用 D 的协调入口在同一业务命令内提交对应状态和审计。
- `LocationService.latest` 返回 D01 的 PositionDTO；`collected_at` 超过 15 秒视为过期（LOCATION_STALE），不能作为有效派单位置；IN_TRIP 的载客累计由 D 的 TripObservationService 负责。
- `RuleCatalogService`：`vehicle_types` 返回启用车型目录；`pricing_at / pricing_version` 返回 D01 PricingSnapshot；`promotion_version` 返回 C01 PromotionSnapshot。名额预留、锁定、核销与版本落入订单都归 D。
- `TicketService.create / append / resolve` 由 C 完成并记 ticket_event / audit_event；涉及退款、异常终止走 D 的协调入口（D08），保留原支付与原评价，不删除原流水。工单处置并发使用 expected_status 条件更新 + 幂等键（service_ticket 无 version 列）。

## 决策记录

- 材料类型沿用设计书 3.3 枚举：IDENTITY / DRIVING / VEHICLE。
- 资质状态、审核状态与车辆审核状态共用 ReviewStatus=PENDING/APPROVED/REJECTED；审核决策 ReviewDecision=APPROVED/REJECTED，退回必须 opinion。
- 资质提交 DTO 的 account_id 为被审核账户，vehicle_id 可空且 material_type=VEHICLE 时必须非空；司机相关查询返回 driver_id=driver_profile.id。
- 出车请求 online=true 必须带 vehicle_id；online=false 不带 vehicle_id；OnlineStatusDTO 在线必填 online_at 与 active_vehicle_id，离线三项为 null。
- 位置上传复用 D01 PointDTO 与 PositionSource，不新增同义坐标系/来源枚举。
- 工单表不新增 version 列，改用 expected_status + Idempotency-Key；如评审决定加 version 列，由 C07 提迁移并协调（见 migration-coordination.md）。
- 工单事件类型 CREATED / EVIDENCE / COMMENT / RESOLVED；追加接口只允许 EVIDENCE / COMMENT，CREATED 与 RESOLVED 由建单与处置命令写入。
- 分页统一 page（≥1，默认1）、page_size（1–100，默认20）、响应 items/page/page_size/total。
- TicketDTO 的 evidence_file_ids 汇总全部证据文件，events 保留原始事件序列，二者均不得覆盖。

## 需要回复确认的事项（等待组员）

1. A01：PrivateFileService 方法签名与 file_id 归属校验约定（C03/C07 取证）；账户启停与 A 的会话撤销衔接。
2. D01：确认 order.ports 里的 DriverEligibilityPort / LocationPort / RuleCatalogPort 与本文协议一致；确认资格拒绝原因码 EligibilityReason 的取值集合；确认 driver_id 与 account_id 的区分。
3. B01：确认页面所需字段（DriverProfileDTO、TicketDTO、分页）与 null 约定。
