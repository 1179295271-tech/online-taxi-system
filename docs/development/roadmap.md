# 四人分阶段开发与提交计划

由tasks.json和catalog.json生成，每项任务同时说明前后端职责、接口依赖和验收。首版任务状态为待开发，后续以任务记录为准。包含骨架需继续完善的能力，按依赖顺序排期。

一项任务通常一个功能PR。较大任务先合契约与fixture，再用同编号后缀PR合实现与页面。前置依赖表示真实联调时要有可用服务，消费者可以先用fixture并行开发。

## 里程碑与合并顺序

| 阶段 | 目标 | 合并和联调安排 |
| --- | --- | --- |
| 0 | 共同契约 | A01、B01、C01、D01并行，确认schema、失败样例、字段和事务入口。 |
| 1 | 账户审核与报价基础 | A02→A03，C02并行，A03后C03，C02后D02。B02独立完成联系人。 |
| 2 | 即时下单与接单 | D03→B04/C04；B03接D02；A04/A05、C05/C10并行。 |
| 3 | 行程到支付闭环 | D04→D05→B05；C06先完成履约，D05/B07后补收入评价联调。 |
| 4 | 预约评价优惠与工单 | D06→B06，B07/C07/C08并行，C08→D07。 |
| 5 | 完整业务与智能服务 | D08→C09，C10→D11，D06/C10→D09，A06→D10→B09。B08并行。 |
| 6 | 算法实验 | D09/D11→D12→C11，核对相同输入、种子、逐行结果和指标。 |
| 7 | 全组验收发布 | A90/B90/C90/D90交叉验收，完成后从dev发发布PR到main。 |

阶段2验收报价到司机接单，阶段3验收载客到可信测试支付，阶段4加入预约/评价/优惠，阶段5补分享/工单/退款/推送和智能服务，阶段6验收可复现实验，阶段7执行AC-01至AC-16与性能检查。

每轮提供方先提交契约，主要消费者检查。D03服务与B04/C04页面可分别PR；D05后B05接支付、C06接收入；B07后C06接司机评价，最终在C90验收全链路。

## 每人任务顺序

| 成员 | 建议顺序 |
| --- | --- |
| A | [A01](#a01) → [A02](#a02) → [A03](#a03) → [A04](#a04) → [A05](#a05) → [A06](#a06) → [A90](#a90) |
| B | [B01](#b01) → [B02](#b02) → [B03](#b03) → [B04](#b04) → [B05](#b05) → [B06](#b06) → [B07](#b07) → [B08](#b08) → [B09](#b09) → [B90](#b90) |
| C | [C01](#c01) → [C02](#c02) → [C03](#c03) → [C04](#c04) → [C05](#c05) → [C10](#c10) → [C06](#c06) → [C07](#c07) → [C08](#c08) → [C09](#c09) → [C11](#c11) → [C90](#c90) |
| D | [D01](#d01) → [D02](#d02) → [D03](#d03) → [D04](#d04) → [D05](#d05) → [D06](#d06) → [D07](#d07) → [D08](#d08) → [D09](#d09) → [D10](#d10) → [D11](#d11) → [D12](#d12) → [D90](#d90) |

## 逐项交付

## 阶段0 · 共同契约

<a id="a01"></a>

### A01 · 统一认证、错误模型与文件契约

- 负责人为A，建议分支为`feature/A01-功能英文名`。
- 前置任务为无，可立即开始契约工作。
- 实现内容为确认角色、会话、错误响应模型，补充 OpenAPI 的错误声明；提交私有文件与短信契约 fixture，保持现有登录兼容。
- 提供或消费的接口包括`GET /health`、`POST /auth/logout`。
- 服务交接为向 B/C/D 提供 current/require、IdentityService 和文件授权约定。
- 验收条件为三角色与失效会话测试；运行时错误和文档字段一致；三位调用方可根据样例编写测试。
- 对应需求为FR-01、FR-02、FR-03。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/4。

<a id="b01"></a>

### B01 · 乘客页面骨架和地图调用契约

- 负责人为B，建议分支为`feature/B01-功能英文名`。
- 前置任务为无，可立即开始契约工作。
- 实现内容为整理乘客首页、预约、详情、历史页路由与 API 边界，定义地图组件和所需 Quote/Order 字段，准备页面 fixture。
- 提供或消费的接口包括内部服务、schema fixture或算法/数据命令，详见本任务与services.md。
- 服务交接为与 D01 对齐报价/订单 DTO，与 C01 对齐车型和优惠目录。
- 验收条件为所有入口可跳转，加载/空数据/失败可展示；地图拒绝定位仍可手工选点的交互已明确。
- 对应需求为FR-04、FR-05、FR-06、FR-07、FR-12。
- 当前进行中，PR为待创建。

<a id="c01"></a>

### C01 · 司机与管理端边界和审核契约

- 负责人为C，建议分支为`feature/C01-功能英文名`。
- 前置任务为无，可立即开始契约工作。
- 实现内容为确定材料类型、资质状态、出车状态、审核版本与 TicketDTO，整理司机/后台路由清单及数据库迁移协调方式。
- 提供或消费的接口包括内部服务、schema fixture或算法/数据命令，详见本任务与services.md。
- 服务交接为给 D01 提供资格、规则和位置服务契约；与 A01 对齐私有材料授权。
- 验收条件为司机提交、管理员审核、司机查询三方样例一致；接单状态写入明确归 D。
- 对应需求为FR-13、FR-14、FR-20、FR-21、FR-22、FR-24。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/8。

<a id="d01"></a>

### D01 · 报价订单契约、状态机与幂等设计

- 负责人为D，建议分支为`feature/D01-功能英文名`。
- 前置任务为无，可立即开始契约工作。
- 实现内容为提交 Quote/Order/Command/Payment/Route/Eta/Fare schemas 和 fixture，细化状态表、锁顺序、幂等记录与内部服务协议。
- 提供或消费的接口包括内部服务、schema fixture或算法/数据命令，详见本任务与services.md。
- 服务交接为消费 A01/C01 契约，交给 B01/C01 评审。数据 schema 先交 C10。
- 验收条件为成功/冲突/报价过期样例均可校验；消费者认可单位、null、版本和来源；确认单体服务调用和事务入口。
- 对应需求为FR-05、FR-06、FR-08、FR-09、FR-15、FR-17、FR-28、FR-29、FR-30、FR-32、FR-33。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/3。

## 阶段1 · 账户审核与报价基础

<a id="a02"></a>

### A02 · 测试短信与注册

- 负责人为A，建议分支为`feature/A02-功能英文名`。
- 前置任务为A01。
- 实现内容为完成 /auth/sms 和 /auth/register，乘客/司机注册页面，短信测试适配器及真实服务接口预留；公开入口禁止创建 ADMIN。
- 提供或消费的接口包括`POST /auth/sms`、`POST /auth/register`。
- 服务交接为SmsPort、VerificationService；与账户唯一手机号事务协调。
- 验收条件为5分钟过期、60秒间隔、用途绑定、一次消费、重复手机号、错误验证码覆盖；测试码仅开发配置展示。
- 对应需求为FR-01、FR-02。
- 当前进行中，PR为待创建。

<a id="a03"></a>

### A03 · 私有文件、个人资料与司乘实名认证

- 负责人为A，建议分支为`feature/A03-功能英文名`。
- 前置任务为A02、C01。
- 实现内容为实现文件上传/受控读取、PATCH /me、POST /me/identity，乘客自愿实名、司机强制实名和头像昵称管理；提交审核记录，不直接通过实名。
- 提供或消费的接口包括`GET /me`、`PATCH /me`、`POST /files`、`GET /files/{id}`、`POST /me/identity`、`POST /me/phone/sms`。
- 服务交接为向 C03 提供 get_owned/open_authorized，复用 C01 审核契约。
- 验收条件为图片须为可解码的 JPG/PNG，证件另支持可读取且未加密的 PDF，每份最多 5 MiB；材料按归属或经办权限读取；提交后 PENDING；C03 审核能更新本人状态。
- 对应需求为FR-03。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/10。

<a id="b02"></a>

### B02 · 联系人维护和乘客资料入口

- 负责人为B，建议分支为`feature/B02-功能英文名`。
- 前置任务为A01、B01。
- 实现内容为补齐联系人新增/编辑/删除与表单；乘客个人资料通过 A 的入口使用公共能力。
- 提供或消费的接口包括`GET /me/contacts`、`POST /me/contacts`、`DELETE /me/contacts/{id}`、`PATCH /me/contacts/{id}`、`GET /me/places`、`POST /me/places`、`DELETE /me/places/{id}`、`GET /me`。
- 服务交接为消费 A 的会话与个人资料接口，不重复实现认证。
- 验收条件为只能维护本人联系人；非法手机号、空数据、重复点击有处理；已有 GET 保持兼容。
- 对应需求为FR-03。
- 当前进行中，PR为待创建。

<a id="c02"></a>

### C02 · 车型、计价与小型联调种子

- 负责人为C，建议分支为`feature/C02-功能英文名`。
- 前置任务为C01。
- 实现内容为先提供可用车型和一套不可变计价版本、开发种子及读取服务；后台完整配置在 C08 继续。
- 提供或消费的接口包括`GET /vehicle-types`。
- 服务交接为RuleCatalogService 供 D02、B03；同步公开目录契约。
- 验收条件为重复初始化不改已有订单；下拉可读；规则版本可追溯；干净数据库迁移可运行。
- 对应需求为FR-22、FR-25。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/9。

<a id="c03"></a>

### C03 · 司机资质、车辆提交与后台审核

- 负责人为C，建议分支为`feature/C03-功能英文名`。
- 前置任务为A03、C01、C02。
- 实现内容为实现司机 materials 提交/列表、管理审核列表与版本化处理、账户详情与启停；支持司机强制和乘客自愿提交的实名材料审核。
- 提供或消费的接口包括`GET /drivers/me`、`POST /drivers/me/materials`、`GET /drivers/me/materials`、`GET /admin/accounts`、`GET /admin/accounts/{id}`、`PATCH /admin/accounts/{id}`、`GET /admin/qualifications`、`POST /admin/qualifications`、`POST /admin/qualifications/{submission_id}/claim`、`POST /files`、`GET /files/{id}`。
- 服务交接为消费 A 的文件授权，发布资格服务给 D；启停调用 A 的会话版本失效机制。
- 验收条件为未审核司机不能出车；通过/驳回有理由与审计；旧版本审核冲突；司乘只能查询自己的材料。
- 对应需求为FR-13、FR-20、FR-21、FR-22。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/12。

<a id="d02"></a>

### D02 · 自主路径、历史均速、计价与报价

- 负责人为D，建议分支为`feature/D02-功能英文名`。
- 前置任务为D01、C02。
- 实现内容为建立有许可来源的小型路网与导入脚本，实现节点匹配、Dijkstra、历史均速 ETA、Decimal 计价、POST /quotes。
- 提供或消费的接口包括`POST /quotes`、`GET /demo/route`、`POST /quotes/driving`、`GET /vehicle-types`。
- 服务交接为消费 C RuleCatalogService；Route/Eta/Fare 内部服务供 B03/C06/D09。
- 验收条件为同点/不可达/单行路正确；预估24.60算例；保存报价、规则与来源；无模型显示 HISTORICAL。
- 对应需求为FR-04、FR-25、FR-32、FR-33。
- 当前进行中，PR为待创建。

## 阶段2 · 即时下单与接单

<a id="b03"></a>

### B03 · 高德地图、选点与正式报价页

- 负责人为B，建议分支为`feature/B03-功能英文名`。
- 前置任务为B01、D02、C02。
- 实现内容为封装 MapPort，接入高德定位/搜索/参考导航、本地预设回退；显示车型、送达路线、时长和费用，报价变化要求确认。
- 提供或消费的接口包括`GET /map/cities`、`GET /map/search`、`GET /map/reverse-geocode`、`GET /map/reference-driving`、`GET /map/static-map`、`GET /map/coordinates`、`GET /vehicle-types`、`POST /quotes`。
- 服务交接为调用 D POST /quotes 与 C 公开车型，Web服务密钥后端保存；C06复用地图。
- 验收条件为拒绝定位可选点；超区/无路提示；同一坐标系；来源明确；不把 /demo/route 当可建单报价。
- 对应需求为FR-04、FR-32、FR-33。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/15。

<a id="c04"></a>

### C04 · 出收车、接单大厅与接单页面

- 负责人为C，建议分支为`feature/C04-功能英文名`。
- 前置任务为C03、D03。
- 实现内容为实现出收车和合格订单大厅，前端调用 accept/reject；提供当前司机资格、位置和负载快照。
- 提供或消费的接口包括`POST /drivers/me/online`、`GET /drivers/me/hall`、`GET /drivers/me/workspace`、`GET /map/nearby-vehicles`、`POST /city/leave`、`POST /orders/{id}/accept`、`POST /offers/{id}/reject`。
- 服务交接为资格服务由 C，订单占用和接拒单由 D03/D06；大厅资格过滤与提交复核同规则。
- 验收条件为未审核/停用/不合车型不可出车或接单；司机只看到可接范围；抢单失败展示最新状态。
- 对应需求为FR-14、FR-15、FR-16。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/18。

<a id="d03"></a>

### D03 · 即时建单、查询、取消与唯一接单

- 负责人为D，建议分支为`feature/D03-功能英文名`。
- 前置任务为D02、A01、C03、A03。
- 实现内容为实现建单、详情、现有列表扩展、取消和 accept；引入幂等、expected_version、订单/司机唯一占用、状态日志与 Outbox 持久化。
- 提供或消费的接口包括`POST /orders`、`GET /orders`、`GET /orders/{id}`、`POST /orders/{id}/cancel`、`POST /orders/{id}/accept`、`GET /me/active-order`。
- 服务交接为调用 A 的会话校验、C 资格与规则，向 B04/C04 提供订单服务。
- 验收条件为MySQL50并发接单最多1人成功；取消/接单竞态只产生合法结果；相同键重放、异内容409；越权拒绝。
- 对应需求为FR-05、FR-08、FR-15、FR-23、FR-28。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/16。

<a id="b04"></a>

### B04 · 即时下单、订单详情与取消

- 负责人为B，建议分支为`feature/B04-功能英文名`。
- 前置任务为B03、D03。
- 实现内容为把报价确认、创建订单、详情、取消接通；历史列表补日期状态筛选，复用 D 统一订单 API。
- 提供或消费的接口包括`POST /quotes`、`POST /orders`、`GET /orders`、`GET /orders/{id}`、`POST /orders/{id}/cancel`。
- 服务交接为调用 D03，消费 A 身份状态；等待状态先用3秒授权查询轮询。
- 验收条件为双击不重复建单；报价变更重新确认；只能查本人；接单竞争和取消结果能刷新。
- 对应需求为FR-05、FR-07、FR-08、FR-12。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/20。

<a id="c05"></a>

### C05 · 位置接收与可信模拟观测

- 负责人为C，建议分支为`feature/C05-功能英文名`。
- 前置任务为C03、D01。
- 实现内容为实现 locations 接口和位置模拟器基础；校验出车/履约关系、时间、坐标与来源，接 D 的观测入口，载客累加与接驾分开。先按D01协议使用观测测试替身验证接收，D04实现真实观测后共同完成入库联调。
- 提供或消费的接口包括`POST /drivers/me/locations`。
- 服务交接为给 D04 提供可信观测；消费 D TripObservationService，地图复用 B。
- 验收条件为每5秒采样可去重；异常跳点标记；IN_TRIP外不累加载客里程；禁止客户端任意总里程入账。
- 对应需求为FR-07、FR-17、FR-33。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/19。

<a id="a04"></a>

### A04 · 认证加固与真实短信适配器

- 负责人为A，建议分支为`feature/A04-功能英文名`。
- 前置任务为A03、C03。
- 实现内容为完善登录频率控制、撤销、禁用及时失效、文件读取授权；按 SmsPort 实现真实渠道配置及可验证测试。
- 提供或消费的接口包括`POST /auth/login`、`PATCH /admin/accounts/{id}`。
- 服务交接为给 C03 账户启停服务，给全部模块统一权限与错误模型。
- 验收条件为失效/停用会话不可继续操作；日志不包含凭据材料；无账号时保留测试模式并记录验收待教师确认。
- 对应需求为FR-01、FR-02、FR-03、FR-20。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/14。

<a id="a05"></a>

### A05 · 支付测试适配器与渠道协议

- 负责人为A，建议分支为`feature/A05-功能英文名`。
- 前置任务为A01、D01。
- 实现内容为实现 PaymentPort 的发起、查询、通知核验和退款查询，测试适配器可模拟成功、失败、超时与未知。
- 提供或消费的接口包括内部服务、schema fixture或算法/数据命令，详见本任务与services.md。
- 服务交接为交给 D05/D08，适配器只返回标准可信结果，不写订单。
- 验收条件为重复渠道键同一交易；伪造来源/错误金额测试；测试与真实接口同契约，生产禁用测试通知入口。
- 对应需求为FR-09、FR-18。
- 当前进行中，PR为待创建。

<a id="c10"></a>

### C10 · 路网及仿真数据生成

- 负责人为C，建议分支为`feature/C10-功能英文名`。
- 前置任务为C01、D01、D02。
- 实现内容为与D对齐数据schema后生成独立日期/批次轨迹、实际时长、载客里程和元数据；先交小样例再扩充数据。
- 提供或消费的接口包括内部服务、schema fixture或算法/数据命令，详见本任务与services.md。
- 服务交接为D提供路网导入与路线快照，C提供独立扰动标签；B提供显示验证。
- 验收条件为种子可复现；同轨迹不跨集合；无预测标签回流；首批5000目标/需求最低量明确；脚本可从空目录复现。
- 对应需求为FR-17、FR-31、FR-32、FR-34。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/21。

## 阶段3 · 行程到支付闭环

<a id="d04"></a>

### D04 · 到达、开始、结束和冻结账单

- 负责人为D，建议分支为`feature/D04-功能英文名`。
- 前置任务为D03、C05。
- 实现内容为实现 arrive/start/end 与 TripObservationService；记录业务开始结束、冻结实际费用、释放司机执行占用。
- 提供或消费的接口包括`POST /orders/{id}/arrive`、`POST /orders/{id}/start`、`POST /orders/{id}/end`、`GET /me/latest-dropoff`、`GET /orders/{id}/guidance`、`GET /city/scenarios/{id}/journeys/{order_id}`、`POST /city/scenarios/{id}/journey-step`、`GET /city/driver-orders/{order_id}/journey`、`POST /city/driver-orders/journey-step`、`POST /orders/{id}/destination`、`POST /orders/{id}/destination/preview`。
- 服务交接为消费 C 观测与资格服务、锁定规则，交 C06/B05。
- 验收条件为非法状态拒绝；结束重复返回原账单；载客13km32min=27.60；接驾/等候不计；异常观测转核查。
- 对应需求为FR-09、FR-17、FR-18、FR-28、FR-33。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/17。

<a id="c06"></a>

### C06 · 履约导航、司机评价与收入页

- 负责人为C，建议分支为`feature/C06-功能英文名`。
- 前置任务为C04、D04。
- 实现内容为接通接驾/送达地图、到达开始结束按钮；收入读取和评价查询接口随提供方任务合入后完成，不阻塞履约页面。
- 提供或消费的接口包括`GET /drivers/me/income`、`GET /orders/{id}`、`POST /orders/{id}/arrive`、`POST /orders/{id}/start`、`POST /orders/{id}/end`、`GET /drivers/me/reviews`。
- 服务交接为消费 D04 状态命令、D05 流水事实、B07 ReviewService；B03 地图。
- 验收条件为只能操作本人订单；版本冲突刷新；实际观测与预测分开；完成B07/D05后补评价收入联调。
- 对应需求为FR-07、FR-17、FR-18、FR-19。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/27。

<a id="d05"></a>

### D05 · 支付核实与唯一结算

- 负责人为D，建议分支为`feature/D05-功能英文名`。
- 前置任务为D04、A05。
- 实现内容为实现 payments、结果查询与 provider 通知；支付确认、优惠核销、收入、状态日志、Outbox同事务，UNKNOWN查询恢复。
- 提供或消费的接口包括`POST /orders/{id}/payments`、`GET /payments/{id}`、`POST /payment-notifications/{provider}`。
- 服务交接为消费 A PaymentPort；为 C06 收入页提供结算事实，B05完成支付页。
- 验收条件为重复回调只一次成功收款与收入；金额不符不确认；未知不发起第二扣款；零元账单可追踪。
- 对应需求为FR-09、FR-18、FR-28。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/26。

<a id="b05"></a>

### B05 · 账单、支付与完成状态

- 负责人为B，建议分支为`feature/B05-功能英文名`。
- 前置任务为B04、D05。
- 实现内容为展示预估/实际费用与差额、发起支付、处理失败/未知、查询结果，完成后显示评价入口。
- 提供或消费的接口包括`GET /orders/{id}`、`POST /orders/{id}/payments`、`GET /payments/{id}`。
- 服务交接为调用 D05，不由浏览器直接把订单改为已完成。
- 验收条件为预估24.60/实际27.60差额3.00可解释；支付重试复用业务键；未知有查询提示。
- 对应需求为FR-09、FR-18。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/32。

## 阶段4 · 预约评价优惠与工单

<a id="d06"></a>

### D06 · 预约、拒单与超时任务

- 负责人为D，建议分支为`feature/D06-功能英文名`。
- 前置任务为D03、D04。
- 实现内容为实现预约建单区间校验、15分钟前触发、30秒指派应答、拒单改派和最终取消；基础可用确定性策略，D09替换匹配算法。
- 提供或消费的接口包括`POST /offers/{id}/reject`、`POST /orders`。
- 服务交接为消费 C 资格，向 B06/C04 提供预约与指派；业务时钟可注入测试。
- 验收条件为预约30分钟后至7天内；区间+前后10分钟冲突；每2秒扫描可重跑；即时5分钟/预约出发后10分钟未接取消。
- 对应需求为FR-06、FR-16、FR-28、FR-29。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/29。

<a id="b06"></a>

### B06 · 预约用车、订单跟踪与恢复

- 负责人为B，建议分支为`feature/B06-功能英文名`。
- 前置任务为B04、D06。
- 实现内容为实现预约表单、触发时刻、取消和预约历史；当前轮询恢复，A06/D10后接推送。
- 提供或消费的接口包括`POST /quotes`、`POST /orders`、`GET /orders`、`GET /orders/{id}`、`POST /orders/{id}/cancel`。
- 服务交接为调用 D06，按订单version更新，地图 ETA 按段显示。
- 验收条件为取消预约不再触发；时区和截止时间可读；断线重查不重复下单；预约与即时页均可演示。
- 对应需求为FR-06、FR-07、FR-08、FR-12。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/31。

<a id="b07"></a>

### B07 · 完成订单评价与司机评价服务

- 负责人为B，建议分支为`feature/B07-功能英文名`。
- 前置任务为B05。
- 实现内容为实现一次评价、评分文本与司机本人评价查询共用服务；与 C06 接通司机查看，平均评分刷新口径版本化说明。
- 提供或消费的接口包括`GET /drivers/me/reviews`、`POST /orders/{id}/reviews`、`GET /orders/{id}`。
- 服务交接为消费 D 完成订单与归属检查，给 C 提供 ReviewService。
- 验收条件为未完成不可评价；同单最多一次，重复请求可恢复；不能读取其他司机评价私有字段。
- 对应需求为FR-11、FR-19。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/34。

<a id="c07"></a>

### C07 · 投诉申诉、爽约与异常处置

- 负责人为C，建议分支为`feature/C07-功能英文名`。
- 前置任务为C03、D04。
- 实现内容为实现司乘 tickets 创建/查询/证据追加，后台受理与处理，司机实名审核复用已有审核功能。先交提交/受理/证据和处置协议；异常终止与退款执行在D08完成后共同验收，之前保留待处理状态。
- 提供或消费的接口包括`POST /tickets`、`GET /tickets`、`POST /admin/tickets/{id}/resolve`、`GET /admin/tickets`、`GET /tickets/{id}`、`POST /tickets/{id}/events`、`GET /files/{id}`。
- 服务交接为文件消费 A03，异常终止/改派/退款调用 D08；给 B08 提供工单页接口。
- 验收条件为保留原始内容/证据；角色和归属正确；敏感决定留审计；行程开始后通过工单处理。
- 对应需求为FR-19、FR-21、FR-24。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/33。

<a id="c08"></a>

### C08 · 计价、优惠与车辆完整后台

- 负责人为C，建议分支为`feature/C08-功能英文名`。
- 前置任务为C02、C03。
- 实现内容为补齐版本发布、有效期/额度、车辆车型维护与启停；提供公开可用优惠目录和条件。
- 提供或消费的接口包括`GET /admin/vehicles`、`POST /admin/vehicles`、`PATCH /admin/vehicles/{id}`、`GET /admin/vehicle-types`、`POST /admin/vehicle-types`、`PATCH /admin/vehicle-types/{id}`、`POST /admin/pricing-versions`、`GET /admin/pricing-versions`、`POST /admin/promotions`、`GET /admin/promotions`、`GET /promotions`、`POST /admin/pricing-versions/trial`、`GET /me/coupons`、`POST /me/coupons/daily`、`POST /admin/coupons`。
- 服务交接为版本供 D07，配置试算调用 FareService，避免C重复计价。
- 验收条件为调价不改历史；重叠版本提示；总额度/用户限次并发条件明确；司机车辆不可绕过审核。
- 对应需求为FR-22、FR-25、FR-26。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/22。

<a id="d07"></a>

### D07 · 优惠预留、释放和核销

- 负责人为D，建议分支为`feature/D07-功能英文名`。
- 前置任务为D05、C08。
- 实现内容为在报价/建单/取消/结束/支付事务中接入优惠版本、名额预留和最终门槛复核。
- 提供或消费的接口包括`POST /quotes`、`POST /orders`、`POST /orders/{id}/cancel`、`POST /orders/{id}/end`、`POST /orders/{id}/payments`。
- 服务交接为调用 C 的只读版本，D 锁活动/用户额度并记录 promotion_hold。
- 验收条件为每单最多一项；取消/不达门槛释放；失败支付保留，成功核销一次；并发名额不超卖。
- 对应需求为FR-09、FR-25、FR-26。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/30。

## 阶段5 · 完整业务与智能服务

<a id="d08"></a>

### D08 · 异常终止、退款与恢复

- 负责人为D，建议分支为`feature/D08-功能英文名`。
- 前置任务为D05、C07、A05。
- 实现内容为实现受控异常终止、退款服务和 admin/refunds；保留实际观测、冻结账单、独立退款/收入冲正，渠道未知继续核实。
- 提供或消费的接口包括`POST /admin/refunds`、`GET /admin/refunds/{id}`、`POST /admin/tickets/{id}/resolve`。
- 服务交接为消费 C 工单决定、A退款适配器；C09承接后台交互。
- 验收条件为原流水保留，重复退款不重复冲正；失败/未知不假定成功；退款后优惠是否恢复按评审结论处理。
- 对应需求为FR-09、FR-18、FR-24。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/35。

<a id="b08"></a>

### B08 · 分享、导出与乘客工单

- 负责人为B，建议分支为`feature/B08-功能英文名`。
- 前置任务为B07、C07。
- 实现内容为实现24小时受限分享、撤销、CSV/PDF导出和乘客投诉页；静态 export 路径优先于动态订单ID。
- 提供或消费的接口包括`GET /orders/export`、`POST /orders/{id}/shares`、`DELETE /orders/{id}/shares/{share_id}`、`GET /shares/{token}`、`GET /orders/{id}/shares`、`POST /tickets`、`GET /tickets`、`POST /files`、`GET /files/{id}`、`GET /tickets/{id}`、`POST /tickets/{id}/events`。
- 服务交接为消费 D 授权订单查询与 C TicketService，文件脱敏。
- 验收条件为他人不可导出；每次≤1000，目标≤10秒；撤销/过期不可访问；CSV防公式注入；公开页不泄露材料。
- 对应需求为FR-10、FR-12、FR-24。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/36。

<a id="c09"></a>

### C09 · 订单监控、报表与退款页面

- 负责人为C，建议分支为`feature/C09-功能英文名`。
- 前置任务为C07、D05、D08。
- 实现内容为实现后台订单筛选与状态轨迹、报表图表、退款处理页面；收入查询口径与支付结算一致。
- 提供或消费的接口包括`GET /admin/overview`、`GET /admin/orders`、`GET /admin/reports`、`GET /admin/map/static-map`、`GET /admin/accounts`、`POST /admin/refunds`、`GET /drivers/me/income`。
- 服务交接为只读订单/结算事实，取消/退款调用 D，启停调用 A/C已实现服务。
- 验收条件为样本订单、成功收款、收入、退款冲正可逐项核对；时间区间和统计分母明确；敏感动作审计。
- 对应需求为FR-18、FR-20、FR-23、FR-24、FR-27。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/38。

<a id="d09"></a>

### D09 · 加权匈牙利智能派单

- 负责人为D，建议分支为`feature/D09-功能英文名`。
- 前置任务为D02、D03、D06、C10。
- 实现内容为实现资格过滤、单源接驾路线/ETA、固定归一化权重、虚拟等待/禁配、匈牙利与提交复核。
- 提供或消费的接口包括`GET /city/capabilities`、`GET /city/current`、`POST /city/join`、`GET /city/resolve`、`POST /city/scenarios`、`POST /city/scenarios/{id}/mode`、`POST /city/scenarios/{id}/orders`、`POST /city/scenarios/{id}/quotes`、`POST /city/scenarios/{id}/respond`、`POST /city/scenarios/{id}/tick`、`POST /city/scenarios/{id}/automatic`、`POST /city/scenarios/{id}/preference`、`GET /drivers/me/dispatch-preference`、`POST /drivers/me/dispatch-preference`。
- 服务交接为消费 C资格/位置、D Route/Eta；返回建议给OrderService提交。
- 验收条件为小矩阵穷举最优；空集合/全禁配可解释；不覆盖并发接单；200×200测全轮耗时，版本可追溯。
- 对应需求为FR-15、FR-16、FR-30、FR-31。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/37。

<a id="a06"></a>

### A06 · 连接鉴权与推送传输基础

- 负责人为A，建议分支为`feature/A06-功能英文名`。
- 前置任务为A04、D01、D03。
- 实现内容为实现WebSocket连接/订阅鉴权与受控internal/events入口基础，和D共定Outbox通知分发及重连协议。
- 提供或消费的接口包括`WS /ws`、`POST /internal/events`。
- 服务交接为消费 D 订单授权查询，只通知不修改订单；B09/C06消费协议。
- 验收条件为5秒内连接鉴权；按订单归属订阅；凭据不进URL；跨进程连接分发方案可用。
- 对应需求为FR-07、FR-28。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/23。

<a id="d10"></a>

### D10 · Outbox业务事件与实时恢复

- 负责人为D，建议分支为`feature/D10-功能英文名`。
- 前置任务为A06、D05、D06。
- 实现内容为实现提交后Outbox扫描、至少一次发布、失败重试及业务事件载荷，保留快照查询作为权威。
- 提供或消费的接口包括`GET /orders/{id}/messages`、`POST /orders/{id}/messages`、`POST /internal/events`。
- 服务交接为调用 A06 传输，B09/C06使用version/event_key去重。
- 验收条件为回滚事务不推送；重复投递不倒退；断线3秒轮询恢复；95%状态可见≤5秒为待验证目标。
- 对应需求为FR-07、FR-28、FR-29。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/41。

<a id="b09"></a>

### B09 · 司乘共享跟踪组件与推送接入

- 负责人为B，建议分支为`feature/B09-功能英文名`。
- 前置任务为B06、A06、D10。
- 实现内容为实现可复用订单订阅/重连组件，乘客详情接推送，和C联调司机位置显示与分段ETA。
- 提供或消费的接口包括`WS /ws`、`GET /orders/{id}`。
- 服务交接为消费 A传输/D事件，交C复用，不把每个页面各写一套订阅逻辑。
- 验收条件为低版本事件丢弃；位置15秒过期标旧；断线查询恢复；隐私和授权生效。
- 对应需求为FR-07、FR-17。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/42。

<a id="d11"></a>

### D11 · 随机森林训练与版本化加载

- 负责人为D，建议分支为`feature/D11-功能英文名`。
- 前置任务为D02、C10。
- 实现内容为按独立批次划分数据、训练集拟合特征、验证调参、锁定测试；保存可信模型manifest并接入分段预测和回退。
- 提供或消费的接口包括内部服务、schema fixture或算法/数据命令，详见本任务与services.md。
- 服务交接为消费 C10 数据，给 D02报价/D09派单统一EtaService。
- 验收条件为无同轨迹泄漏；特征仅预测时可得；按接驾/载客分别评估；模型缺失/非法值回退；可复现训练。
- 对应需求为FR-33、FR-34。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/40。

## 阶段6 · 算法实验

<a id="d12"></a>

### D12 · 算法对比与实验接口

- 负责人为D，建议分支为`feature/D12-功能英文名`。
- 前置任务为D09、D11。
- 实现内容为实现 algorithm-runs 创建与查询，离线/后台运行三类场景与RF对基准评估，产出逐行预测、配置、版本和指标。
- 提供或消费的接口包括`POST /admin/algorithm-runs`、`GET /admin/algorithm-runs`、`GET /admin/algorithm-runs/{id}`。
- 服务交接为给 C11提供run_id/metrics，指标定义见algorithms。
- 验收条件为同数据种子策略对照；报告等待/成功/空驶，MAE/MAPE零标签失败回退；不达目标如实记录。
- 对应需求为FR-30、FR-31、FR-32、FR-33、FR-34。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/43。

<a id="c11"></a>

### C11 · 实验结果页面与报表核验

- 负责人为C，建议分支为`feature/C11-功能英文名`。
- 前置任务为C09、D12。
- 实现内容为完成算法实验查看/启动页面，展现配置、样本数、版本和图表，和D核对统计与性能结果。
- 提供或消费的接口包括`POST /admin/algorithm-runs`、`GET /admin/algorithm-runs`、`GET /admin/algorithm-runs/{id}`。
- 服务交接为调用 D12，启动长任务只返回run_id和状态。
- 验收条件为角色限制、失败状态和产物版本可见；指标能追溯原始结果，实验与运营报表口径分开。
- 对应需求为FR-27、FR-31、FR-34。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/44。

## 阶段7 · 全组验收发布

<a id="a90"></a>

### A90 · 权限与环境验收

- 负责人为A，建议分支为`feature/A90-功能英文名`。
- 前置任务为A04、A05、A06。
- 实现内容为认证、文件、启停回归；干净安装、发布环境配置与操作说明。
- 提供或消费的接口包括内部服务、schema fixture或算法/数据命令，详见本任务与services.md。
- 服务交接为四人相互复核，问题回到对应任务修复。
- 验收条件为需求AC-01至AC-16逐项记录证据，关键失败项修复后重跑；完成发布PR。
- 对应需求为FR-01、FR-02、FR-03、FR-20。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/25。

<a id="b90"></a>

### B90 · 乘客全流程与浏览器验收

- 负责人为B，建议分支为`feature/B90-功能英文名`。
- 前置任务为B08、B09、D07。
- 实现内容为即时、预约、取消、付款、评价、导出、分享及断线全流程。
- 提供或消费的接口包括内部服务、schema fixture或算法/数据命令，详见本任务与services.md。
- 服务交接为四人相互复核，问题回到对应任务修复。
- 验收条件为需求AC-01至AC-16逐项记录证据，关键失败项修复后重跑；完成发布PR。
- 对应需求为FR-03、FR-04、FR-05、FR-06、FR-07、FR-08、FR-09、FR-10、FR-11、FR-12。
- 当前进行中，PR为待创建。

<a id="c90"></a>

### C90 · 司机后台和数据验收

- 负责人为C，建议分支为`feature/C90-功能英文名`。
- 前置任务为C10、C11、B07。
- 实现内容为审核、出收车、履约、收入、申诉、后台监控报表及仿真数据复现。
- 提供或消费的接口包括内部服务、schema fixture或算法/数据命令，详见本任务与services.md。
- 服务交接为四人相互复核，问题回到对应任务修复。
- 验收条件为需求AC-01至AC-16逐项记录证据，关键失败项修复后重跑；完成发布PR。
- 对应需求为FR-13、FR-14、FR-15、FR-16、FR-17、FR-18、FR-19、FR-20、FR-21、FR-22、FR-23、FR-24、FR-25、FR-26、FR-27。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/46。

<a id="d90"></a>

### D90 · 核心并发与算法验收

- 负责人为D，建议分支为`feature/D90-功能英文名`。
- 前置任务为D07、D08、D10、D12。
- 实现内容为MySQL接单竞态、预约重入、支付回调、优惠名额、模型回退和性能验证。
- 提供或消费的接口包括内部服务、schema fixture或算法/数据命令，详见本任务与services.md。
- 服务交接为四人相互复核，问题回到对应任务修复。
- 验收条件为需求AC-01至AC-16逐项记录证据，关键失败项修复后重跑；完成发布PR。
- 对应需求为FR-15、FR-16、FR-18、FR-28、FR-29、FR-30、FR-31、FR-32、FR-33、FR-34。
- 当前进行中，PR为https://github.com/1179295271-tech/online-taxi-system/pull/45。

## 需求覆盖

| 需求 | 相关交付任务 |
| --- | --- |
| FR-01 | A01、A02、A04 |
| FR-02 | A01、A02、A04 |
| FR-03 | A01、A03、B02、A04 |
| FR-04 | B01、D02、B03 |
| FR-05 | B01、D01、D03、B04 |
| FR-06 | B01、D01、D06、B06 |
| FR-07 | B01、B04、C05、C06、B06、A06、D10、B09 |
| FR-08 | D01、D03、B04、B06 |
| FR-09 | D01、D04、A05、D05、B05、D07、D08 |
| FR-10 | B08 |
| FR-11 | B07 |
| FR-12 | B01、B04、B06、B08 |
| FR-13 | C01、C03 |
| FR-14 | C01、C04 |
| FR-15 | D01、C04、D03、D09 |
| FR-16 | C04、D06、D09 |
| FR-17 | D01、C05、D04、C06、C10、B09 |
| FR-18 | D04、C06、A05、D05、B05、D08、C09 |
| FR-19 | C06、B07、C07 |
| FR-20 | C01、C03、A04、C09 |
| FR-21 | C01、C03、C07 |
| FR-22 | C01、C02、C03、C08 |
| FR-23 | D03、C09 |
| FR-24 | C01、C07、D08、B08、C09 |
| FR-25 | C02、D02、C08、D07 |
| FR-26 | C08、D07 |
| FR-27 | C09、C11 |
| FR-28 | D01、D03、D04、D05、D06、A06、D10 |
| FR-29 | D01、D06、D10 |
| FR-30 | D01、D09、D12 |
| FR-31 | C10、D09、D12、C11 |
| FR-32 | D01、D02、B03、C10、D12 |
| FR-33 | D01、D02、B03、C05、D04、D11、D12 |
| FR-34 | C10、D11、D12、C11 |

AC及业务规则见[共同业务规则](../requirements/business-rules.md)。所有任务还需满足角色归属、异常反馈、迁移与接口类型同步。

## 计划调整

先在PR说明任务范围与依赖变化，再同时修改tasks.json/catalog.json并重生成文档。拆分任务保留追踪编号，PR增加后缀。完成态记录实际PR及验收证据。
