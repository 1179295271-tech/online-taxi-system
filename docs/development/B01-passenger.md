# B01 乘客端页面与地图契约

[阶段 0 分工](roadmap.md#b01)对应需求 V0.5 的 FR-04、FR-05、FR-06、FR-07、FR-12，界面见 UI-02 至 UI-04。字段按设计 V0.4 表 3-60、3-61、3-62 和[仓库接口约定](../api/conventions.md)核对。本轮交付可点击的页面和调用方样例，正式业务接口仍由各负责人按计划接入。

## 从乘客首页走一遍

按[根目录说明](../../README.md)启动本地演示，选择“乘客”并登录。四条路由由 [passenger.ts](../../frontend/src/router/passenger.ts) 注册，访客回到登录页，其他角色回到各自首页。路由守卫只负责界面，数据归属由服务端按会话检查。

| 入口 | 路径 | 本轮验收 |
| --- | --- | --- |
| 现在出发 | `/passenger` | 默认北门到图书馆，点击“查看预估”显示模拟 1.2 公里、5 分钟、8.00 元。交换或修改任一点会清空旧结果。 |
| 预约用车 | `/passenger/reservation` | 选定北京时间，按 BR-03 提示 30 分钟至 7 天的范围。只预览固定路线，不发送预约请求。 |
| 我的订单、历史行程 | `/passenger/history` | 使用本人分页列表。可见加载、失败重试、空列表或订单行。模拟示例单独展示，不计入总数。 |
| 订单详情 | `/passenger/orders/:id?page=1` | 从订单行进入，按字符串 ID 在本人当页结果中取摘要。未命中提示返回重选。只有演示模式下的 `example` 展示固定详情。 |

`GET /health` 未返回 `demo=true` 时隐藏地图演示、模拟报价及示例详情。已有的 `GET /me/contacts`、`GET /orders` 和开发专用 `GET /demo/route` 仍走项目 HTTP 封装。模拟预估没有 `quote_id`，不参与下单。订单分页变化可能使摘要无法重现，D03 提供详情后改为按 ID 授权查询。

## 地图交互与数据边界

[TripMap.vue](../../frontend/src/components/TripMap.vue) 通过 `v-model:origin` 和 `v-model:destination` 与表单同步，当前只接受已生成的 `Place` 预设地点。选择起点后自动切到终点，两个选项均可手动切换。示意图折线只表示选点顺序，预估来自开发接口。

点击“获取定位”才向浏览器请求位置。拒绝、超时或不支持时保留原有输入，允许直接点图或使用下拉框。授权后只展示定位精度，不上传、不持久化真实坐标，也不把真实坐标误标成校园节点。高德接入归 B03。

| MapPort 操作 | 成功结果与失败处理 |
| --- | --- |
| `locate()` | 浏览器返回 WGS84 坐标、精度和采集时刻。失败后手选。 |
| `search(keyword, region)` | 带坐标系和来源的候选点。没有结果时允许重搜，高德故障时可选本地预设点。 |
| `reverse_geocode(point)` | 地点描述或空值。无地址时保留点位并提示重选。 |
| `reference_driving(origin, destination)` | 参考路线标记 AMAP，不用于计费。失败不影响独立路网的结果。 |
| `to_display_coordinates(points)` | 按许可转换到统一坐标系，无法转换时明确报错。 |

B03 与 C06 复用地图边界。地图服务密钥只放后端。搜索、逆地址和参考导航代理为 [API-067 至 API-069](../api/catalog.md)，本轮没有注册新路由。D 负责路网可达性和允许上下车节点匹配，未确认节点前不能用示意点下单。

## 交给 C01 和 D01 评审

[消费端类型](../../frontend/src/types/passenger.ts)与[样例](../../frontend/src/views/passenger/fixtures.ts)供联调前核对。已有字段复用生成的 `OrderSummary` 和 `OrderStatus`。下列未发布的字段以后端负责人确认的 Pydantic 和生成类型为准。

| 对接人 | 输入和输出 | 需要确认 |
| --- | --- | --- |
| C01 | API-065、066。车型提供 `id/code/name`，优惠按车型、预计原价和出发时刻查询 | 核对优惠版本 ID、展示名和适用条件。空目录不自动替用户选择，提交时由 D 复核。 |
| D01 | API-022。起终点、车型、出发时刻和可空优惠版本换取 `QuoteDTO` | 计价版本字段、到期时刻、送达路线与 ETA、费用明细。ID 和金额用字符串，距离用米，时长用秒。 |
| D01 | API-023 至 025。建单只传 `quote_id/type/appointment_at`，另带幂等键。详情读取 `OrderDTO` | 核对接驾与送达 ETA 的嵌套结构、脱敏司机与车辆、位置来源、更新时间、版本和差额。未结算为 null，已结算零元显示 0.00。 |

`ROUTE_UNAVAILABLE` 保留选点和预约时间供重试。后续写操作遇到 `STATE_CONFLICT` 应刷新权威版本再确认，报价过期或优惠变化需重新报价。页面不写订单状态，不计算账单。实际下单、取消、预约调度、导出分别随 B04、B06、B08 和相应服务推进。

## 复验

在根目录运行 `python scripts/dev.py --check`。在已安装 Playwright、可使用 Edge 的环境中启动演示服务，另开终端运行 `python scripts/smoke_b01.py`。浏览器脚本模拟拒绝定位、服务失败、延迟响应和订单样例，检查四种页面宽度以及关闭演示模式后的行为。它不会创建订单。全组三角色回归沿用 `python scripts/smoke.py`。
