# A90 权限与环境验收

验收基线为 `dev@a905742`，含 C05 与 D04 的真实观测服务联调。A04、A05、A06 已分别通过 PR #14、#11、#23 合入。本次复核 FR-01、FR-02、FR-03、FR-20，发布判定还需 B90、C90、D90 的业务证据和四人交叉复核。当前结论为暂缓发布到 main。

## 在本机复验

在空工作区按根目录 README 安装 Python、Node 和 pnpm。在仓库根目录运行以下命令。首次安装应创建新的 `backend/.venv`、`frontend/node_modules` 和开发数据库；复验时保留自己的业务数据库。

```sh
python scripts/dev.py --setup
python scripts/dev.py --check
```

本次 Windows 干净安装使用 Python 3.14.4、Node 24.24.0、pnpm 11.25.0，经后端约束文件、前端冻结锁文件安装。另在空 SQLite 库连续执行两次 `python -m app.seed --migrate`，确认仅有三个演示账户。团队基线 Python 3.12 和 MySQL 8.4 由仓库 CI 复验。

本轮全量回归通过 406 项后端测试、51 项前端测试，计划校验、格式、类型检查及前端生产构建均通过。另建仅安装运行依赖的 Python 环境，验证了 pip check、空库迁移、Alembic check 和从安装包加载 API。

权限专项可在 backend 激活虚拟环境后运行：

```sh
python -m pytest -q tests/test_a01_contract.py tests/test_a02_registration.py tests/test_a03_profile.py tests/test_a04_auth.py tests/test_a05_payment.py tests/test_a06_events.py tests/test_a90_environment.py
```

| 复核对象 | 复验入口与判定 |
| --- | --- |
| 认证与会话 | A01–A04 覆盖短信注册、换绑、过期、退出及两分钟内连续五次错误后第六次进入一分钟倒计时。A04 验证管理员停用后拒绝登录，重新启用仍拒绝旧会话，新登录可读本人文件。 |
| 实名与私有文件 | A03、C03、C04 检查乘客可跳过实名，司机审核通过后才可出车，证件按所有者或经办权限读取。D03 检查订单归属。A06 复核订阅中的会话和归属。 |
| 渠道与环境 | A04 使用模拟 HTTPS 响应验证云片注册及换号模板、失败处理和敏感字段。A05 验证测试支付在生产模式下拒绝使用。两者均未向真实用户发送短信或发起扣款。 |
| 开发初始化 | 原脚本先迁移再检查能否写入样例。现由开发初始化入口在操作数据库前读取环境；A90 从进程变量和 .env 两种入口验证生产配置被拒绝，指定的空数据库文件未创建。 |

## 发布操作

1. 在独立发布目录检出待验 SHA。备份现用代码版本、数据库、私有资料目录及对应证件密钥，在副本上验证可恢复。准备 MySQL 8.4 专用库和具有相应权限的迁移、运行账号。保留服务器原有环境配置。
2. 在 backend 创建并激活 Python 3.12 虚拟环境，运行 `python -m pip install -c requirements.lock .`。按[生产环境模板](../../backend/.env.production.example)从密钥管理系统注入配置，或保存在仅服务账号可读的 backend/.env。后端命令的工作目录均为 backend。
3. 设置 `APP_ENV=production`、实际 MySQL 连接串及 HTTPS 的 `WEB_ORIGIN`。将 `PRIVATE_FILE_ROOT` 指向站点静态目录之外的持久目录，多个进程访问同一份文件。通过受控渠道预置 `IDENTITY_DOCUMENT_KEY`（Fernet 密钥），升级和恢复时沿用原密钥。使用事件发布时，在本机发布端及 API 配置相同的 `INTERNAL_EVENTS_TOKEN`。使用真实短信时配置云片密钥和两个已审核模板，各含一个 `{code}`；地图 Web 服务密钥仅在后端配置。真实支付及获授权的路网数据仍待相应成员接入或提供。
4. 在数据库副本先执行 `python -m alembic upgrade head`、`python -m alembic current`、`python -m alembic heads` 和 `python -m alembic check`。核对 current 与唯一 head 一致，再对发布库执行迁移。生产库只执行迁移。开发初始化会另外创建演示账号和教学数据。
5. 在 frontend 运行 `pnpm install --frozen-lockfile` 与 `pnpm run build`，将 dist 部署到 HTTPS 站点，为前端路由配置 index.html 回退。在 backend 的虚拟环境启动 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log`。同源代理将 /api/v1/ 发给后端，透传 WebSocket Upgrade，仅信任实际代理的协议头；/internal/ 仅供本机服务调用。生产站点需独立配置 TLS，VITE_API_BASE 默认为 /api/v1。
6. 从站点访问 `GET /api/v1/health`，确认返回 200、data.status 为 ok、data.demo 为 false；匿名访问 `GET /api/v1/me` 应为 401，开发预览 `GET /api/v1/demo/route` 应为 404。用经授权的验收账户登录、退出，再确认旧会话失效。使用已审批的真实服务时记录脱敏回执与追踪号。若失败，停止切流，将流量切回上一版本；若数据库或私有材料格式不兼容，先停止写入，再按演练过的恢复点一并恢复数据库、文件与密钥。

本轮在独立空 SQLite 库以生产配置演练显式迁移、结构核对和实际 Uvicorn HTTP 请求。迁移为 a060002，账户数为 0，三个 HTTP 检查分别得到 200 / 401 / 404。公网 TLS、真实短信到账、生产 MySQL 数据恢复和真实支付需在部署环境另行记录。

## 全系统验收证据

表中 Python 文件位于 [backend/tests](../../backend/tests)，并发用例位于 [backend/mysql_tests](../../backend/mysql_tests)。可在 backend 运行 `python -m pytest -q tests/文件名.py` 复验；mysql_tests 仅对 CI 专用临时 MySQL 库运行。部分通过的行列出已有证据和达到整项验收仍需执行的步骤。

| 验收 | 已有证据与结果 | 待复验或交接 |
| --- | --- | --- |
| AC-01 验证码 | A02 registration 覆盖成功、错误、过期、跨用途、重用及发送间隔。A04 auth 覆盖云片两种用途的请求与异常响应。自动化契约通过。 | 如需运营商真实收件，由 A 使用授权号码与正式模板补回执；无渠道时按 A04 约定请教师确认验收方式。 |
| AC-02 即时单全程 | A02 登录、B04 建单、D03 接单、D04 到达／开始／结束至待支付均有测试及状态记录。 | B90/C06/D05/B07 串联同一笔订单，核对支付、收入、评价及日志。 |
| AC-03 预约 | D01 policies 覆盖预约状态转换；尚缺定时任务的集成记录。 | B06/D06/D90 验证时间冲突、重复触发及取消后不触发。 |
| AC-04 并发接单 | test_d03_concurrency.py 包含 50 名司机争同单、取消与接单竞争断言。[基线 MySQL 8.4 CI](https://github.com/1179295271-tech/online-taxi-system/actions/runs/52697163824) 通过。 | D90 在最终候选版本重复同组用例，保留该次 CI 链接。 |
| AC-05 改派超时 | D01、D03 覆盖拒绝已有有效指派和占用释放。 | D06/D09/D90 补连续拒单、30 秒应答超时及最终无人接单时的订单、司机状态。 |
| AC-06 支付幂等 | A05 payment 覆盖重复通知、交易及金额不符、超时恢复与并发退款。 | D05/D90 核对业务支付回调仅一次收款和一次收入入账。 |
| AC-07 权限 | C04 online_hall 验证未通过资质禁止出车；A03/A04 验证证件、会话与启停；D03 orders 验证本人订单，A06 验证订阅归属。 | 收入流水接口接入后，C90 与 A 补本人、其他司机与无会话对照。 |
| AC-08 历史与报表 | C08 admin_catalog 验证计价历史版本不可变，D04 trip 验证账单按锁定版本冻结。 | C09/C90/D07 对同一组订单逐笔核对汇总、优惠和报表。 |
| AC-09 分享导出 | 当前基线缺少分享与导出的完整业务接口，尚无整项运行证据。 | B08/B90 覆盖本人范围、脱敏、撤销、过期、导出上限及 CSV 公式处理。 |
| AC-10 派单对比 | C10 simulation 验证固定种子可重现及数据切分。 | C11/D09/D12/D90 保留三场景同种子策略对比、规模、复杂度与耗时。 |
| AC-11 路线及 ETA | D02 routing 对所有点对与独立 Floyd-Warshall 结果比对；D02 quote 验证历史均速 ETA。 | D11/D12 提供模型独立测试集误差和基准对比。 |
| AC-12 工单 | 当前基线尚无投诉、爽约、申诉直至处置的全套证据。 | B08/C07/D08/C90 关联原订单、证据与处置记录后重跑。 |
| AC-13 地图降级 | B03 map 覆盖上游超时及恢复，D02 quote 验证不可报价时无残留报价。 | B90 用浏览器拒绝定位，手选地点，并串联超区、无路、渠道恢复至下单。 |
| AC-14 分段时间 | D02 quote 覆盖接驾／载客分段历史预测；D04 trip 覆盖开始后刷新及缺失依据。 | B09/D11 按 08:00 → 08:06 → 08:34 复验页面时刻与模型回退来源。 |
| AC-15 预估与实付依据 | D02 quote 的样例为 24.60 和 27.60；D04 trip 检查接驾不计费及锁定版本，C08 复算示例。 | B05/D07 用同一带优惠订单串联报价、实际账单及页面差额。 |
| AC-16 优惠核销 | C08 admin_catalog 覆盖优惠版本、额度与候选列表；A05 覆盖渠道重试。 | D07/D90 验证取消释放、支付失败再试及重复成功只核销一次。 |

四人复核时在任务 PR 附候选 SHA、测试命令、通过数与 CI 链接；业务流程附脱敏订单号、状态或账本对照。关键失败回对应任务修复，在新 SHA 重跑该项与相关回归。B90、C90、D90 补齐证据并完成相互复核后，由组内从通过验收的 dev 创建到 main 的发布 PR。
