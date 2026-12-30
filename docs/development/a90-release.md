# A90 权限与环境验收

A90 对应 FR-01、FR-02、FR-03、FR-20。本次以 `dev@aa67067` 为集成基线，已包含 [D90 核心验收](d90-core-acceptance.md)及 [C90 司机与后台验收](c90-acceptance.md)。A90 交付认证、文件、账户启停回归与部署复验。四人交叉复核及正式发布另行登记。

## 本地复验

在独立空目录检出候选提交，安装团队基线 Python 3.12、Node 24、pnpm 11。以下命令在仓库根目录执行。开发安装会创建虚拟环境、前端依赖和带样例的数据库，请使用独立工作区。

```sh
python scripts/dev.py --setup
python scripts/dev.py --check
```

权限专项在 backend 激活项目虚拟环境后运行。测试使用独立数据库。

```sh
python -m pytest -q tests/test_a01_contract.py tests/test_a02_registration.py tests/test_a03_profile.py tests/test_a04_auth.py tests/test_a05_payment.py tests/test_a06_events.py tests/test_a90_environment.py tests/test_c06_income.py tests/test_b08_sharing.py tests/test_d10_outbox.py
```

| 复核对象 | 判定依据 |
| --- | --- |
| 认证与会话 | A02–A04 覆盖短信注册、换绑、会话过期和退出。两分钟内连续五次输错密码后，第六次进入一分钟倒计时。停用账户后拒绝登录与原会话，重新启用须重新登录。 |
| 角色与归属 | 乘客实名可选。司机及车辆经审核后方可出车。A03/A04 覆盖私有文件、审核授权和停用后访问。A06 校验订单订阅归属。C06 用同一笔已支付订单验证本人有收入、另一司机为空，匿名为 401，乘客及管理员查询司机本人收入接口为 403。 |
| 渠道 | A04 用模拟供应商响应验证云片注册及换号模板；A05、D05、D08 验证测试支付、回调与退款。现场真实渠道须单独记录脱敏回执。 |
| 初始化与发布 | A90 分别经环境变量和 .env 验证生产环境拒绝开发初始化。开发空库可重复初始化；生产模板在独立进程驱动空库迁移，检查唯一 head、结构一致、零账户及三个 HTTP 探针。 |

## 本轮运行记录

Windows 复验基于 `aa67067` 合入 A90 后的工作树。在空目录使用 Python 3.14.4、Node 24.24.0、pnpm 11.25.0 执行 `--setup`：Python 使用锁定版本的本地 wheel，前端按冻结锁文件从缓存安装 166 个包，开发迁移及演示初始化成功。生产另建虚拟环境，仅安装项目运行依赖，`pip check` 通过。

本轮后端 620 项通过，前端 18 个文件共 163 项通过，类型检查及生产构建通过。初次 Windows 格式检查发现两个优惠券测试被 Git 检出为 CRLF；在 .gitattributes 中为 JavaScript 指定 LF 后，重新检出的文件通过 Prettier，测试内容与索引一致。

生产演练在独立空 SQLite 库上进行。Alembic 升级至唯一 head `d100002`，结构核对通过，账户数为 0。安装包启动的 Uvicorn 实际返回 health 200（demo=false）、匿名 me 401、演示路线 404。订单扫描与事件发布均在空库完成单次运行。A90 环境及 C06 收入专项共 6 项通过。团队 Python 3.12 与 MySQL 8.4 的集成基线记录见 [dev CI](https://github.com/1179295271-tech/online-taxi-system/actions/runs/52777288038)。部署环境的公网 TLS、正式渠道及备份恢复需在现场核验。

## 生产部署与回退

1. 记录待发布提交、当前运行版本及数据库 revision。备份数据库、站外私有文件、两份加密密钥和已启用的模型/实验登记文件，在副本上演练恢复。准备 MySQL 8.4 专用库，分别授权迁移及运行账户。
2. 在 backend 创建、激活 Python 3.12 虚拟环境，运行 `python -m pip install -c requirements.lock .` 和 `python -m pip check`。由部署方将[生产模板](../../backend/.env.production.example)填入仅服务账号可读的 backend/.env 或注入各进程。设置真实数据库、HTTPS 的 WEB_ORIGIN、站外持久 PRIVATE_FILE_ROOT。IDENTITY_DOCUMENT_KEY 和 TRIP_SHARE_KEY 分别使用独立、持久的 Fernet 密钥，各实例共享相应用途的密钥；缺少分享密钥时创建分享会返回 503。重启与恢复沿用原值。
3. 云片需配置服务密钥及两个已审核、各含一个 `{code}` 的模板。高德 Web 服务密钥仅注入后端。真实支付适配器、授权路网及来源数据按对应业务验收条件准备。启用 ETA 模型时同时设置受信 manifest 和经复核的 SHA-256；启用实验时配置 EXPERIMENT_REGISTRY 并预先登记数据、模型和摘要。参见 [D11](d11-random-forest-eta.md) 与 [D12](d12-algorithm-experiments.md)。
4. 在数据库副本依次运行 `python -m alembic upgrade head`、`python -m alembic current`、`python -m alembic heads` 和 `python -m alembic check`，确认 current 与唯一 head 一致后，在发布库执行迁移。生产库仅执行迁移；开发 seed 会创建教学数据。
5. 在 frontend 执行 `pnpm install --frozen-lockfile` 与 `pnpm run build`，将 dist 部署到 HTTPS 站点，为前端路由配置 index.html 回退。API 与下列后台进程均在 backend 启动，使用相同的发布版本和业务库。由进程管理器管理常驻任务与重启。

| 进程 | 启动命令与配置 |
| --- | --- |
| API | `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log`。同源代理转发 /api/v1/ 及 WebSocket Upgrade。/internal/ 只供本机调用。 |
| 预约与指派 | `python -m app.workers --scan-orders --watch`，扫描预约到期、指派超时和最终接单期限。 |
| 订单事件 | `python -m app.workers --publish-events --watch`。发布进程与 API 同机，INTERNAL_EVENTS_PORT 指向本机 API 监听端口，两端 INTERNAL_EVENTS_TOKEN 一致。重启后继续扫描尚未确认的事件。见 [D10](d10-outbox.md)。 |
| 支付与退款恢复 | 由调度器定期单次执行 `python -m app.workers --reconcile-payments --reconcile-refunds`。按原渠道键核实未决交易，保留待人工复核结果。见 [D05](d05-payment-settlement.md) 与 [D08](d08-refund-recovery.md)。 |
| 管理员实验 | 开放实验功能时独立启动 `python -m app.modules.intelligent.experiments --watch`。登记后用管理员任务核对状态与实验产物。 |

6. 切流前从站点检查 GET /api/v1/health 返回 200 且 data.demo 为 false，匿名 GET /api/v1/me 返回 401，GET /api/v1/demo/route 返回 404。使用授权验收账户验证登录、退出、旧会话失效及材料归属；以受控订单检查预约触发、事件发布和重新查询快照。记录候选 SHA、环境及脱敏结果。
7. 如需回退，停止新写入及各后台进程，切回兼容的 API、前端与 worker。数据格式不兼容时，按演练恢复点一并恢复数据库、私有文件、密钥和模型版本；恢复接流前重做探针及流水核对，对恢复点后可能已送达渠道的交易按原请求键对账。

## AC-01 至 AC-16

各项测试定位及原始结果见 [D90 用例映射](d90-cases.json)、[D90 实测报告](d90-evidence.json) 与 [C90 对照记录](c90-acceptance.md)。下表按可核验的范围记录结果。

| 验收 | 已验证的内容 | 发布前仍需核对 |
| --- | --- | --- |
| AC-01 验证码 | A02/A04 校验用途、过期、重用、间隔与供应商错误。 | A 用授权号码记录真实收件，或记录教师认可的验收方式。 |
| AC-02 即时单全程 | D04 履约至账单、D05 支付及唯一收入、B07 本人评价、C06 司机履约均有回归记录。 | B90 串联同一订单的乘客浏览器流程，与司机侧及账单对照。 |
| AC-03 预约 | D06/D90 验证 50 个 worker 只触发一次、时间冲突、取消与触发竞争及本机触发时延。 | 核心自动化已通过。 |
| AC-04 并发接单 | D03 的 MySQL 用例验证同单 50 名司机只有一人成功、单司机争两单及取消竞争。 | 核心自动化已通过。 |
| AC-05 改派超时 | D06/D09 验证拒绝后改派、应答超时竞争、最终无人接单取消。 | 核心自动化已通过。 |
| AC-06 支付幂等 | D05/D90 验证重复回调、金额不符、唯一收入及退款冲正。 | 真实渠道的收款及退款回执，或教师确认的课程验收方式。 |
| AC-07 权限 | A03/A04/A06、C03/C04/C06 及 D03 已覆盖私有材料、启停、出车、订单、订阅和司机收入隔离。 | A/C 交叉签认授权账户的操作记录。 |
| AC-08 历史与报表 | D04 锁定账单版本，C09 核算收入、退款及净额，D07/D90 验证优惠订单流水。 | 组员在同一优惠单上核对后台汇总与逐笔流水。 |
| AC-09 分享导出 | B08 验证本人范围、脱敏、撤销、过期、CSV 公式防护及 PDF。 | B90 留存浏览器实际下载与分享、1000 条导出耗时。 |
| AC-10 派单对比 | D09/D12/D90 三场景同输入对比及 200×200 的 30 轮测量；C11 复核展示。均衡等待改善 1.29%，低于 5% 目标。 | D 记录指标处置与复测结论，真实道路及线上并发仍待验。 |
| AC-11 路线与 ETA | 1000 节点、5000 条边上 100/100 条查询与独立算法一致；750 条独立测试段上两段随机森林 MAE 均略高于历史基准。 | D 复核误差目标与真实道路适用性。 |
| AC-12 工单 | B08/C07 验证申诉、证据与处置，D08 验证终止、退款冲正和保留原记录。 | B/C 交叉核对同一工单在两端的可见结果。 |
| AC-13 地图降级 | B03/D02 验证服务超时、恢复、无路或超区时不生成有效报价。 | B90 在浏览器拒绝定位后手选；记录真实地图渠道结果。 |
| AC-14 分段时间 | D90 验证 08:00 接驾、08:06 上车、08:34 到达；D11 验证模型回退，B09 验证断线恢复。 | B90 核对浏览器显示的时刻和回退来源。 |
| AC-15 预估与实付 | D02/D04 按锁定版本验证 24.60、27.60 两个样例、载客里程和优惠；C08 同源试算。 | 核心自动化已通过，乘客端展示随 B90 走查。 |
| AC-16 优惠核销 | D07/D90 在 MySQL 验证最后名额、取消释放、失败重试、重复支付仅核销一次。 | 核心自动化已通过，与 AC-08 共用优惠订单对账。 |

## 发布决定

A90 分支的评审目标为 dev。C90、D90 已合入。B90 浏览器验收、四人交叉复核、真实渠道验收口径与未达算法目标均需保留处置记录。各负责人在候选版本记录 SHA、命令和脱敏证据；关键失败回到对应任务修复后重跑。全组确认后按 [Git 流程](git-workflow.md) 发起 dev 到 main 的发布 PR。
