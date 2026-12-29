# 四人职责与代码归属

每人负责本模块前后端，跨模块以接口和服务交接。A/B/C/D 是成员代号，采用下表分工建议。D 的订单和算法负担较重，因此 A 提供支付渠道适配器及同步基础设施，B 提供地图，C 提供位置与仿真数据。D 保留计费、支付确认、调度和模型训练的业务责任。

| 成员 | 后端目录与职责 | 前端目录与页面 | 数据表主要维护责任 |
| --- | --- | --- | --- |
| A | auth、core、integrations/sms，协助 integrations/payment 和同步连接基础 | views/auth、stores/auth、登录注册/实名/个人资料，公共文件上传组件 | user_account、auth_session、sms_challenge、private_file |
| B | passenger、integrations/amap | views/passenger、api/passenger、公共地图组件、乘客订单详情与支付入口 | emergency_contact、review、trip_share |
| C | driver、admin，模拟行驶与数据生成脚本 | views/driver、views/admin、司机履约页面与后台全部页面 | driver_profile、vehicle、qualification_submission、driver_location、driver_shift、vehicle_type、pricing_rule_version、promotion、promotion_version、service_ticket、ticket_event、audit_event |
| D | order、intelligent、业务 workers，支付业务和渠道可信结果入账 | 共用 views/order 与订单 API 封装、实验接口，B/C 在各自页面消费 | ride_order、dispatch_offer、order_status_log、trip_sample、payment_record、refund_record、settlement_entry、promotion_hold、promotion_quota、request_dedup、outbox_event、road_network、road_node、road_edge、route_quote、algorithm_run |

“维护责任”用于协调模型与迁移。订单协调事务可以通过其他模块服务修改司机占用、优惠额度等关联数据，不把一张表变成不可跨越的孤岛。

## 共同文件协调

| 内容 | 协调人 | 参与人 |
| --- | --- | --- |
| 后端 app/main.py、core、前端 stores/auth 与通用路由守卫 | A | 相关模块负责人 |
| router/index.ts 中页面注册 | A 整合 | B/C/D 分别提供模块路由清单 |
| 地图、选点、坐标显示 | B | C 的导航页、D 的路网 |
| 表结构和 Alembic 多分支整合 | C | 每张表负责人，D 复核交易相关约束 |
| 订单枚举、计价、锁顺序、幂等 | D | B/C 对接页面，A 复核认证 |
| OpenAPI 和 api.d.ts | 每次 PR 作者重生成 | 消费接口的组员检查 |
| 依赖清单、锁文件、CI、启动脚本 | A | 引入依赖的成员 |

## 需要特别区分的业务

- B 写“下单、取消、支付”页面，D 写对应后端接口与事务。B 不重复写订单控制器。
- C 写“接单、到达、开始、结束”页面，D 的订单服务修改状态与司机占用。C 提供资格与位置服务，D 提交时复核。
- A 接收司乘实名材料与私有文件，C 用审核入口处理 qualification_submission。乘客自愿实名且不影响乘车，司机各类材料按版本审核，保留原始材料和审核历史。
- C 的位置接收接口核实本人的出车和履约关系，再调用 D 的载客观测入口追加 trip_sample，不能信任浏览器的累计里程。
- C 发布计价与优惠版本，D 用锁定版本报价、预留和核销，历史订单不随新版本改价。
- A 实现 TestPaymentAdapter/真实渠道接口并做适配器测试，D 负责金额、订单核对与唯一入账，C 写退款审核页面并调用 D 的退款服务。
- C 写实验查看页面，D 实现算法、训练与实验，C 提供独立仿真观测数据，B 提供路线显示。

每个成员的逐项任务在 [开发计划](roadmap.md)，每个接口的唯一后端负责人在 [接口目录](../api/catalog.md)。当前根目录的 VS Code 个人设置不属于本次协作规范修改。
