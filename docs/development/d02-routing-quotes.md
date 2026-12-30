# D02 自主路径、历史均速、计价与报价

从 `origin/dev 57b22eb` 建立 `feature/D02-routing`，消费 D01 契约、C02 `rule_catalog` 和 A 的会话校验。对应 FR-04、FR-25、FR-32、FR-33、BR-02/09/13/15、AC-11/13/14/15。当前完成本地实现，组员评审与 B03 页面联调待完成。

## 已实现与调用边界

| 服务 | 实现 | 后续使用方 |
| --- | --- | --- |
| 路网导入 | intelligent/network_import.py，来源与许可、格式校验、不可变版本、重复导入保护 | C10 数据、后续路网管理 |
| RouteService | intelligent/routing.py，80 米节点匹配、有向 Dijkstra、前驱边、单源树 | B03 报价，C06 详情，D09 派单 |
| EtaService | intelligent/eta.py，历史总米数/总秒数计算均速；有效期及观测截止校验 | D02、D09；D11 增加 RF |
| FareService | order/fare.py，Decimal 按载客米/秒计价，最终 HALF_UP 到分 | D04 结算、D07 优惠、C08 试算 |
| 报价命令 | order/quote.py，消费 C02 规则并在单次事务保存完整快照 | B03/B04，D03 建单复核 |
| 前端调用 | src/api/order.ts 的 createQuote，复用 http.ts 和生成类型 | B 的正式报价页面 |

前端正式地图和选点页面属于 B03，本任务提供 API、类型与调用封装。现有 `/demo/route` 改为真实运行教学路网上的算法，仍是开发预览，不返回 quote_id，也不落报价；其数值由算法计算，不再是固定字典。默认北门→体育馆为 1,300 米 / 182 秒 / 8.00 元。

## 启动和试用

在该分支根目录执行 `python scripts/dev.py --setup`、`python scripts/dev.py`。Swagger 为 http://127.0.0.1:8000/docs，登录演示乘客后使用 Authorize。初始化会导入 [路网样例](../../data/road_network/README.md)，不会覆盖原车型/计价/账户数据。

`POST /api/v1/quotes` 只允许已登录且有效的乘客，无需乘客实名。输入沿用 QuoteRequest，车型 ID 使用 `GET /vehicle-types` 实际返回值；节点 ID 可省略，服务端按坐标匹配。示例（departure_at 按实际需要更新）：

```json
{
  "origin": {"name":"北门","longitude":117.1,"latitude":39.1,"coord_system":"GCJ02"},
  "destination": {"name":"体育馆","longitude":117.108,"latitude":39.1,"coord_system":"GCJ02"},
  "vehicle_type_id":"1",
  "departure_at":"2027-01-02T08:00:00+08:00",
  "promotion_version_id":null
}
```

创建成功为 201，使用统一 data/trace_id 包装；报价有效期为服务端生成时刻后 2 分钟，不以未来预约出发时刻起算。坐标/节点超区或无路返回 422；无启用车型返回 422；无可用路网/计价/历史速度返回 503。优惠快照/名额在 C08/D07 接通前，非空 promotion_version_id 明确返回 409 PROMOTION_UNAVAILABLE。不会静默忽略优惠，不会创建失败报价记录。

QuoteDTO 追加两个兼容默认字段，已同步 D01/OpenAPI/TypeScript：`simulated` 表明路网或速度依据为合成，`historical_basis_version` 为本次历史统计版本，可空。旧 fixture 仍可通过后端校验；B01 的输出样例已补字段。B03 应同时展示路线来源、ETA 方法、更新时间与模拟标记，并展示返回的匹配节点，乘客确认后才将 quote_id 交给 D03 建单。

## 规则与保存内容

- C02 `vehicle_types` 校验启用车型；`pricing_at` 按出发时刻选择有效版本，区间为含起点、不含终点。不复制 C 的规则查询，也不修改旧规则。
- 节点只在服务区域、相同坐标系、允许上下车且距选点不超过 80 米时匹配。提供 node_id 时也检查坐标，禁止拿远处 ID 绕过范围。步行匹配距离不计车程。同点返回空边序列、零米与零秒，但仍按起步价计算。
- Dijkstra 使用邻接表、最小堆与 Decimal 路段长度，忽略停用边，保留单行方向；平行边和等长路径稳定处理。`tree_from` 可供 D09 一名司机复用多个订单；最短距离不代表最短时间。
- 历史均速为观测总米数除以总秒数，预测秒数=路线米数×观测秒数/观测米数。先按观测截止/有效期校验，再计算至毫秒；缺失/过期/未来观测返回 UNAVAILABLE，报价返回 ETA_UNAVAILABLE，不用零值替代。PICKUP/SERVICE 分段，当前示例使用同一份明确标记的教学依据，尚未做真实分段训练或精度评估。
- 计价使用起步费＋超出公里费＋超出分钟费－优惠，最低为零。内部 Decimal，最终总额 HALF_UP 两位，展示分项差额写 rounding_adjustment。12km/28min/优惠5元=24.60，13km/32min/优惠5元=27.60；API 目前优惠未接通，5元算例在纯计价服务验收。
- route_quote 保存本人 account_id、节点、边序列、路线折线、请求及匹配地点、车型、出发时刻、路网及来源许可、历史统计、ETA、计价规则及费用快照、生成/失效时间。库内 UTC-naive，接口带时区，ID/金额字符串。外层报价命令提交，三个计算服务不 commit。D03 必须再校验所有者、有效期和当前规则，不信任客户端应付金额。
- 本轮复用已迁移的路网与报价表，无 schema 变更和新依赖。默认教学路网仅供开发测试，未接高德真实导航、随机森林训练、建单或调度。

## 验证

已通过 `python scripts/dev.py --setup`、`python scripts/dev.py --check`、`python scripts/check_team_plan.py`：后端 263 项、前端 24 项，Ruff、Prettier、TypeScript 与 Vite 生产构建通过。OpenAPI、D01/C01 契约、前端类型及计划重生成后内容一致（忽略 Windows 换行符差异）。新增后端 D02 测试包含独立 Floyd-Warshall 全点对校验、单行/不可达/同点、平行/等长路径、节点匹配、导入格式/幂等/不可变、历史回退边界、Decimal 舍入、鉴权与报价持久化/失败回滚。前端测试验证报价统一调用、ID/时区保持和错误传播。

性能命令在 backend 虚拟环境执行 `python -m app.modules.intelligent.benchmark`。本机 Windows 11、Python 3.14.4，seed=42，1000 节点/5000 有向边/100 次查询：P95=6.130ms、最大=6.769ms。测量仅包含已加载图上的 Dijkstra、路径恢复及 DTO，不含 DB/HTTP，不代表端到端性能或 ETA 准确率；团队 Python 3.12 与 MySQL 8.4 由仓库 CI 进一步复验。

## 交接

PR #13 同步 `dev 0ed4bd0`，合入 A05 支付适配器及 C03 审核功能；OpenAPI 与前端类型冲突按合并后的源码重新生成。新增回归检查确保报价与资质审核接口同时保留。同步后完整检查通过：后端 303 项、前端 24 项，以及格式、类型检查和生产构建。

B03 可调用 `createQuote`，消费生成类型并显示 simulated/HISTORICAL，成功前不能建单。C06 在 D03/D04 接通详情后复用路线和 ETA。D03 读取当前保存的报价快照复核并锁定规则。C10 使用路网版本与边序列生成独立观测；D11 按既定数据划分训练，保持 EtaPort/RoutePort/FarePort 调用签名。
