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

## 接口核对与评审范围

[乘客页类型](../../frontend/src/types/passenger.ts)引用 [D01 自动生成的类型](../../frontend/src/types/d01.d.ts)。[页面样例](../../frontend/src/views/passenger/fixtures.ts)由对应后端模型校验。现有订单列表仍使用运行接口的 `OrderSummary`。报价、建单和完整订单详情属于契约验证，尚未调用正式服务。

| 对接方 | B01 用到的内容 | 当前结果 |
| --- | --- | --- |
| A01 | 乘客身份、会话、统一错误响应 | 沿用登录和请求封装，路线失败样例按 `ErrorResponse` 校验。 |
| C | API-065、066 | 车型按目录准备 `id/code/name`。优惠版本 ID、展示名和条件为样例，待 C 确认。正式服务排在 C02、C08。 |
| D01 | API-022，报价请求和结果 | 校验起终点、车型、出发时刻、优惠版本、计价规则、报价到期时间、路线、送达时间和费用明细。ID 和金额为字符串，距离用米，时长用秒。 |
| D01 | API-023 至 025，建单和详情 | 建单传 `quote_id/type/appointment_at`，幂等键放请求头。即时单的预约时间为 null，预约单传带时区时间。详情使用 `order_type`、`vehicle.plate_no`、`pickup_eta`、`service_eta`，同时核对位置来源、更新时间和费用差额。 |

接驾或送达时间不可用时不显示为零分钟。未结算金额为 null，已结算零元显示 0.00。示例中的车牌与司机信息均为模拟数据。

后续接入正式服务时，路网匹配后的上车点和下车点须由乘客确认。`ROUTE_UNAVAILABLE` 保留选点和预约时间供重试。`STATE_CONFLICT` 按订单 ID 刷新状态和版本。`QUOTE_CHANGED` 应重新获取或展示替代报价，由乘客确认后再建单。页面不写订单状态，不计算账单。

## 复验

在仓库根目录运行 `python scripts/dev.py --check` 和 `python scripts/check_team_plan.py`。使用项目的后端虚拟环境和 Node.js 24 校验前端实际导出的 9 份样例，覆盖报价请求、报价结果、即时单、预约单、订单详情、状态冲突、报价过期、路线失败、空历史列表。

- Windows 命令为 `backend\.venv\Scripts\python.exe scripts\check_b01.py`。
- Linux 和 macOS 命令为 `backend/.venv/bin/python scripts/check_b01.py`。

启动本地演示服务后，在已安装 Playwright 且可使用 Edge 的环境中另开终端运行 `python scripts/smoke_b01.py`。脚本检查定位被拒后手选、预估失败重试、历史记录加载和空列表、示例详情、关闭演示模式等场景，覆盖 320、390、820、1280 像素宽度，不创建订单。全组三角色回归沿用 `python scripts/smoke.py`。
