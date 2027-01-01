# D01 报价订单契约交付

此目录为 D 成员交付给 A/B/C 的第一轮契约，依据团队接口规范及设计书 V0.3。分支 feature/D01-order-contracts 从 dev 的 06f6754 创建。当前完成数据结构、样例、纯状态转换/幂等规则和服务 Protocol，业务 API 仍由 D02/D03/D04/D05 后续实现。

## 从哪里开始

| 内容 | 文件 |
| --- | --- |
| 数据模型 | backend/app/modules/order/schemas.py、intelligent/schemas.py |
| 纯状态与幂等规则 | backend/app/modules/order/policies.py |
| 跨成员服务协议 | backend/app/modules/order/ports.py |
| 仿真数据样本结构 | backend/app/modules/intelligent/dataset.py |
| 请求/响应样例及清单 | 本目录 fixtures/manifest.json |
| 可读取的契约 schema | contracts.openapi.json |
| 前端契约类型 | frontend/src/types/d01.d.ts |
| 状态和事务详细约定 | state-and-transactions.md |
| 交接与待确认事项 | handoff.md |

本页代码路径均相对仓库根目录。contracts.openapi.json 的 paths 为空，仅提供 schema，不作为后端 Swagger 的已实现 API。docs/api/openapi.json 和 frontend/src/types/api.d.ts 继续描述实际运行接口。既有订单列表 OrderSummary 保持兼容。

前端可直接引用类型，例如

```typescript
import type { components } from "../../types/d01";
type Quote = components["schemas"]["QuoteDTO"];
type CreateOrder = components["schemas"]["CreateOrderRequest"];
```

样例中的账号、路线、交易均为固定测试数据。B/C 可以按 fixtures 做测试替身，替换为正式接口时保持结构一致。测试支付结果只能经服务端适配器核验，不把响应 fixture 用作真实收款依据。

## 验证和生成

在 backend 的项目虚拟环境运行

```sh
python -m pytest tests/test_d01_contracts.py tests/test_d01_policies.py
python -m app.export_d01
```

在 frontend 运行

```sh
pnpm run api:d01
```

根目录 python scripts/dev.py --check 同样执行相关后端测试。导出产物必须与 Python 源码同次提交，CI 检查重复生成无差异。D01 没有新增数据库表、迁移或虚假成功路由。

## 字段约定

ID 是正整数字符串，报价输入只接收地点、车型、出发时刻与优惠版本，不接收乘客ID或客户端价格。地点 node_id 可以为空，由自主路网匹配，已选节点由服务端复核。金额为两位小数字符串，算法距离米/时长秒为有限非负数字，必要的未知值显式 null。

创建订单请求使用 type，订单响应使用 order_type，分别沿用现有设计。即时订单 appointment_at 为 null，预约订单必须提供带时区时间。30分钟至7天等相对当前业务时钟的限制在 D03/D06 服务验证，模型不读取墙钟。

OrderCommand 包含 expected_version，取消增加 reason，接单增加可空 offer_id；到达/开始/结束不接收客户端账单或总里程。Idempotency-Key 位于 HTTP header。详情显式区分 pickup_eta/service_eta、estimated_fare/actual_fare，未知支付状态为 null。退款请求金额来自受控管理审批，仍需服务端核实上限。

同点路线允许 distance_m=0、edge_ids=[]。UNAVAILABLE ETA 的时长/到达/模型版本均为 null；RF 必须带模型版本；HISTORICAL 不冒充 RF。能报价的 QuoteDTO 必须有可用载客 ETA。D02 仍需判断出发时刻、报价有效期、可达性与规则。

城市真实地址报价新增 `EtaMethod.AMAP`，表示高德驾车规划提供的预计时长，不带 RF 模型版本。与 `route.source=AMAP` 一起写入报价和订单快照；普通 `/quotes` 仍使用自主 Dijkstra 与 RF/历史均速。开始行程按实际上车时间重新计算到达时刻，保留供应商时长及其更新时间。共享 `/map/reference-driving` 仍仅提供参考数据，不能由前端直接提交金额。

FareDTO 校验显示分项加舍入调整后与应付总额一致，实际账单与预估的差额单列。计价公式仍由 FareService 实现，契约校验不能代替规则验证。

## 本次范围和确认状态

D01 代码与测试交付后进入 A/B/C 待确认状态。尚无其他组员的实际评审结论，不在任务表中宣称已完成全组认可。与 A01 的统一错误封装、C01 的资格/计价版本返回以及 B01 的页面字段完成评审后，更新 D01 状态为 done 并记录 PR。

D01 运行的状态图校验只限制可达边，实际服务还要做身份、归属、版本、时间、资格、支付来源和观测质量验证。纯幂等策略不提供数据库互斥和持久恢复，D03/D05 必须在 MySQL 实现并验证。

## 本次验证结果

完整检查通过，包含102项后端测试（D01新增94项）、2项前端测试、4项计划回归校验、格式、TypeScript和生产构建。19份样例全部按契约校验。D01生成schema与前端类型可重复生成，现有运行接口内容保持兼容。

评审见[PR #3](https://github.com/1179295271-tech/online-taxi-system/pull/3)。D01实现交付后等待A/B/C确认，正式报价、建单、支付和算法执行按后续任务继续。
