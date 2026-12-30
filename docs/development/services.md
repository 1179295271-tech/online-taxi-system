# 跨模块服务与调用关系

以下为 D01、A01、C01、B01 要确认的内部 Python 服务边界，当前大部分待实现。模块化单体内部直接调用 Python 服务，不把模块间所有调用都改成 HTTP。后端接口按 catalog 的唯一负责人实现。

| 提供人 | 服务 | 输入与输出 | 调用人及任务 | 事务约定 |
| --- | --- | --- | --- | --- |
| A | IdentityService.require_active、require_identity、current_user | 可信会话 → account_id/role/identity_status，禁用或撤销报错 | B/C/D，所有写入；D03/D04 | 外层命令内复核账户，服务不替订单 commit |
| A | IdentityService.change_account_status | 目标账户及启停状态 → 更新状态与会话版本；并发冲突返回 409 | C03 账户启停 | C 在同一事务提交状态、版本和审计 |
| A | PrivateFileService.get_owned、open_authorized | file_id、principal、用途 → 已校验材料或受控文件流 | C03/C07，A03 | 检查所有者及审核读取权限，不暴露磁盘路径 |
| A | SmsPort.send / VerificationService.consume | 手机、用途、挑战 → 发送结果或一次消费结果 | A02 | 消费与注册唯一手机号事务协调 |
| B | MapPort.search、reverse_geocode、reference_driving | 地点和区域 → 坐标、来源、参考路线 | B03、C06；D 只接收统一坐标和节点 | 外部调用在加锁前完成 |
| C | DriverEligibilityService.inspect、validate_locked | driver_id、车型、业务占用区间 → 合格状态/失败原因 | D03/D04/D09 | D 按统一锁顺序复核，占用由 D 改 |
| C | RuleCatalogService.vehicle_types、pricing_at、promotion_version | 车型/时刻/版本 → 不可变规则快照 | B03，D02/D07 | 发布版本由 C，订单锁版本与名额由 D |
| C | LocationService.latest | driver_id → 坐标系、来源、采集时间、过期标记 | D09、C04 | 超过 15 秒不能作为有效派单位置 |
| D | RouteService.match_node、shortest_path | 路网版本、统一坐标/节点 → 边序列、折线、米数、来源 | D02/D09，B03/C06 经报价/详情间接调用 | 算法纯计算，输入快照和版本可追溯 |
| D | EtaService.predict | route、departure_at、segment_type → 秒数/来源/模型版本 | D02/D09/D04 | 无模型走有效历史均速，无依据返回不可预测 |
| D | FareService.calculate | 锁定规则、载客米/秒、优惠 → 明细与总额 | D02/D04/D07，C08 规则试算 | Decimal 纯计算，冻结账单在外层命令提交 |
| D | OrderService.create、cancel、accept、arrive、start、end | principal、命令、幂等键和版本 → OrderDTO | B04/B05/B06，C04/C06/C07 | D 持有事务，订单、占用、日志、Outbox 同步提交 |
| D | TripObservationService.record、finalize | 已校验坐标/可信模拟观测、订单和时间 → 累计载客米数/质量 | C05 接收位置时调用，D04 结束时冻结 | IN_TRIP 才累加载客观测，去重，异常拒绝自动收费 |
| A | PaymentPort.initiate、query、verify_notification、refund、query_refund | 锁定金额、渠道键、原始通知 → 可信标准结果 | D05/D08 | 只访问渠道，绝不自行修改订单/结算 |
| D | PaymentService.initiate、confirm、reconcile、refund | 订单/支付、可信结果 → 唯一确认或 UNKNOWN | B05、C09；A05 提供适配器 | 验来源/金额，收款、收入、核销、事件同事务 |
| B | ReviewService.submit、list_for_driver | 已完成本人订单与评分 → 唯一评价/司机本人列表 | B07，C06 | B 创建评价，调用 D 的授权订单查询，统计评分的更新时间写入契约 |
| C | TicketService.create、append、resolve | 订单/证据/决定 → 工单及事件 | B08/C07，D08 | 行程终止、退款交给 D；工单结果和状态事件一致 |
| D | ScheduleService.scan、DispatchService.propose/commit | 业务时钟、订单司机快照 → 触发/候选指派/未匹配原因 | D06/D09，worker | 算法只建议，提交时复核，条件更新防重复 |
| A/D | EventTransport / OutboxPublisher | event_key/数据库事件编号 → 授权订阅推送 | A06 建连接基础；D10 业务事件 | 提交后至少一次通知，重复事件去重，断线查快照 |
| D | ExperimentService.run/read | 数据版本、策略/模型、种子 → metrics、产物与状态 | C11，D12 | 离线/后台运行，不在 HTTP 请求中长时间训练 |

A06 的订单订阅、跨进程通知回执与断线恢复约定见 [A06 事件传输](a06-event-transport.md)。

## 示例调用

B 的乘客页面 → POST /orders（D）→ A 的乘客会话校验 → C 的车型/规则快照 → D 的报价复核和创建事务 → 状态日志与 Outbox。乘客 ID 取自会话。

C 的接单页面 → POST /orders/{id}/accept（D）→ A 会话检查 → C 资格服务 → D 固定锁序与版本复核 → 同一事务保存司机占用与订单绑定。多个请求竞争只保留一次成功转换。

C 的位置页面 → POST /drivers/me/locations（C）→ 关系和采样校验 → D 载客观测入口。IN_TRIP 结束由 D 获取实际观测后计算账单，接驾距离不计费。

C 的退款页面 → POST /admin/refunds（D 提供）→ C 工单授权 → A 支付适配器 → D 核实并写退款/冲正，C 展示结果。渠道 UNKNOWN 保留查询任务，不能假定已退款。

## 无可用依赖时

消费者使用任务中的 schema fixture 或依赖注入测试替身，写明 simulated/source/method。真实 HTTP 路由只在后端能力完成时注册。开发替身可以推进测试库的业务，但测试支付确认仍走服务端标准可信结果校验。路网与模型失败不能返回伪造零距离或零 ETA。生产配置禁用演示入口。

## D05 支付交接

支付后端见 [D05 说明](d05-payment-settlement.md)。B05 使用 createPayment/getPayment 和冻结账单；C06 从 settlement_entry 的 INCOME 事实读取收入，金额为本单实际实收，退款由 D08 独立冲正。D05 只核销 D07 已预留并结束复核的优惠，不承担优惠预留。A05 PaymentPort 调用在业务锁释放后执行；D05 用原渠道键查询恢复。A06 可消费带订单 version 的 payment_changed Outbox，发布扫描留 D10。

## D09 批量指派交接

`order.schedule.scan` 逐单处理定时转换，再调用 [D09](d09-weighted-dispatch.md) 的 `DispatchService.propose` 生成只读建议。释放快照后由 `DispatchService.commit` 加锁并调用 C 的资格服务复核，订单服务在同一事务创建指派、占用司机、推进订单并写日志和 Outbox。拒绝和超时的司机在本订单周期内排除。D06 的单对 `schedule.propose` 仅保留为基础策略和兼容测试入口。B06 和 C04 的接口及司机应答流程不变。

## D06 预约与指派交接（原基础策略）

B06/C04 调用方法与 worker 运行见 [D06 说明](d06-scheduling.md)。`order.schedule.scan` 每单提交，消费 C 资格服务；`propose` 在同一事务创建指派、占用司机、推进订单并写日志/Outbox。司机通过 `GET /drivers/me` 获取本人 `pending_offer`，接受需订单版本和 offer_id，拒绝需 offer_id、原因和幂等键。D09 可替换候选计算，必须保留提交时锁序、资格复核、唯一有效指派和超时排除规则。

## D08 异常终止与退款交接

C07 批准 TERMINATE 时在持工单锁前委托 `order.termination.resolve`，实际账单、司机释放、工单和审计原子提交。C09 通过 `POST /admin/refunds` 执行有效工单退款，`GET /admin/refunds/{id}` 按原键核实；`order.refund.reconcile_pending` 支持 worker 恢复。A05 渠道调用在持久意图提交、业务锁释放后执行；只有可信确认写独立负收入流水。接口、锁序和失败处理见 [D08 说明](d08-refund-recovery.md)。

## D11 分段 ETA 交接

报价、D09 接驾派单、载客开始复用 `EtaService.from_db` / `from_history(...,db=db)`；模型由部署方配置可信 manifest 和 pin，失败走有效历史均速，无依据返回 UNAVAILABLE。训练 CLI 消费 C10 日期/批次，不在请求中训练。产物、特征和独立评估见 [D11](d11-random-forest-eta.md)，D12 可消费 report/predictions，但不能把合成成绩作为真实效果。

## D12 实验与 C11 交接

`intelligent.experiments.create/listing/detail` 提供管理员持久化实验任务及分页产物，HTTP 登记仅返回 202 的 run_id/status。独立 `python -m app.modules.intelligent.experiments --watch` 消费任务；`experiment_register` 登记经审核摘要的数据/模型。C11 从生成的 ExperimentDetail 读取三场景派单、分段 ETA、路径、完整轮性能及代码/数据/模型版本。任务执行成功与指标达标分开展示，逐行核验接口、错误/中断恢复和真实适用范围见 [D12](d12-algorithm-experiments.md)。
