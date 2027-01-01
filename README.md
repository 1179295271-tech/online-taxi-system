# 同途出行 · 网约车预约管理系统

《软件设计与编程实践》四人课程项目。单仓库管理 Vue 3 + TypeScript + Vite 前端、FastAPI + SQLAlchemy 后端及 Alembic 数据库迁移。

乘客与司机默认进入实际业务。乘客搜索或点选地址、获取高德道路报价，并查看附近有效真实定位的空闲车辆；司机出车、上传真实定位，在服务半径内抢单或接受平台指派，接单后通过司机履约页查看接驾地图、导航、到达、开始和送达。无在线运力时不生成车辆或伪造接单成功。

乘客统一从 `/passenger` 选点、比较车型与优惠、下单。支持即时和预约；开发或测试环境可在选点页选择“使用示例路线”并查看司机联演码，司机 `/driver/simulation` 输入场景码加入、接单并控制模拟行程。乘客行程列表标明示例记录，场景位置、运力与结算单独核算。入口与职责见[实际业务与模拟场景分离](docs/development/mode-separation.md)，完整操作见[双端分步演示](docs/development/step-demo.md)。底图依赖本地后端 `AMAP_WEB_SERVICE_KEY`，本地支付仍为TEST，不发生真实扣款。

## 在 VS Code 中启动

打开仓库根目录，安装 Python 3.12 或更新版本和 Node.js 24（含 npm）。推荐 pnpm 11.25.0。找不到 pnpm 时，脚本会通过 npx 调用对应版本。以下命令使用当前终端中的 python。

首次克隆或依赖、迁移更新后，在根目录执行

```sh
python scripts/dev.py --setup
```

脚本在 backend/.venv 安装依赖，按锁文件安装前端依赖，升级本地数据库并添加演示账号。默认使用 backend/ride.local.db，不必配置数据库账号。重复执行不会重置已有账户。仅在独立开发数据库执行初始化。

日常启动使用

```sh
python scripts/dev.py
```

打开 [前端](http://127.0.0.1:5173)、[Swagger](http://127.0.0.1:8000/docs) 或 [健康检查](http://127.0.0.1:8000/api/v1/health)。用 Ctrl+C 结束两个服务。Vite 自动更新页面，后端代码修改后重启。也可从 VS Code 的“终端 → 运行任务”选择初始化、运行或检查。

| 登录页演示按钮 | 测试手机号 | 当前可操作的功能 |
| --- | --- | --- |
| 乘客 | 19900000001 | 选择起终点、确认报价、即时叫车、查询和取消本人订单、维护紧急联系人 |
| 司机 | 19900000002 | 查看车辆、出车状态和本人订单 |
| 管理员 | 19900000003 | 查看人数、出车数和订单总量 |

点击角色按钮填表，再点击登录。开发样例密码为 `RideDemo!26`，仅用于本机测试。三个角色都能查看个人资料并退出。演示按钮预填初始手机号，换绑后请手动输入新号码和原密码。重复初始化会保留已有角色的账户。初始订单列表为空。应用默认只监听本机，请勿将演示库用于正式部署。

## 开发边界

### D09 智能派单

订单扫描已默认使用[加权匈牙利派单](docs/development/d09-weighted-dispatch.md)。接驾路线和 ETA 复用 D02 的有向路网和历史均速，订单服务在提交前重新检查司机资格、位置、占用与订单版本。每轮最多处理 200 单和 200 名司机。随机森林训练由 D11 接入。

### 接入 D09 前的阶段记录

现已接入数据库会话、Argon2 密码校验、后端角色与归属过滤、请求追踪号和错误格式。默认会话为 30 分钟，退出后服务端撤销，前端仅在当前标签页保存访问凭据。登录后可在 Swagger 的 Authorize 中填入 access_token 试用接口。接口使用 /api/v1 前缀，ID 和金额按字符串传输。

账户模块已支持测试短信注册、资料维护、手机号换绑和实名材料提交。乘客自愿实名，司机须提交证件、本人照片、驾驶证和行驶证供人工审核。D02 已接通自主 Dijkstra、历史均速 ETA、Decimal 计价及 `POST /quotes`，保存两分钟有效的报价快照。开发路线预览复用上述算法，生产配置不注册该预览路由。默认路网与速度依据均为明确标记的教学合成数据，生产环境拒绝使用；真实路网需按许可来源导入。D03 已接通即时建单、本人列表与授权详情、开始前取消、司机唯一接单及有效指派应答，持久化幂等结果、状态日志与 Outbox。B04 乘客端可即时叫车、查看和取消订单，C04 司机端可出车和抢单。接单大厅需要有效的司机位置。D04 已接通到达/开始/结束、载客观测服务与实际账单冻结，并与 C05 位置上传接口衔接；观测不足或异常时明确返回待核查，不生成实际账单。D05 已接通测试渠道支付、可信通知、授权查询与原请求键恢复，成功后唯一结算并保存司机收入。B05 在乘客订单详情展示实际账单、费用差额和支付结果，C06 可查看司机收入。D06 已接通预约建单、确定性基础指派、司机接拒单及超时扫描；D08 已接通工单批准异常终止、退款独立冲正与原键恢复；D09 智能匹配和模型训练仍待实现。A06 已接通授权订单订阅和跨进程事件通知，自动发布及页面实时更新分别由 D10、B09 接入，详见 [A06 事件传输](docs/development/a06-event-transport.md)。真实高德、短信和支付渠道待接入。后台任务入口可在 backend 虚拟环境执行 `python -m app.workers` 检查数据库版本；加 `--reconcile-payments --limit 100` 可单次恢复未决支付，`--reconcile-refunds --limit 100` 恢复未决退款；加 `--scan-orders --watch --limit 100` 每 2 秒扫描预约、指派与接单期限。D02 使用方法、交接和验证见 [报价开发说明](docs/development/d02-routing-quotes.md)。

- **[四人开发规范与任务入口](docs/development/README.md)**
- [A90 权限回归、发布操作与 AC-01 至 AC-16 验收记录](docs/development/a90-release.md)
- [B04 乘客即时下单、订单详情与取消验收](docs/development/B04-passenger-orders.md)
- [B05 乘客账单、测试支付与完成状态验收](docs/development/B05-passenger-payment.md)
- [B07 乘客评价、司机本人查询与评分规则](docs/development/B07-order-reviews.md)
- [B08 受限分享、本人行程导出与乘客工单](docs/development/B08-passenger-services.md)
- [D03 订单服务、调用样例与并发验收](docs/development/d03-order-lifecycle.md)
- [D04 行程履约、观测服务与冻结账单](docs/development/d04-trip-billing.md)
- [D05 支付核实、未知结果恢复与唯一结算](docs/development/d05-payment-settlement.md)
- [D06 预约、指派应答与超时扫描](docs/development/d06-scheduling.md)
- [D08 异常终止、退款与恢复](docs/development/d08-refund-recovery.md)
- [技术栈与编码规则](docs/development/standards.md)、[完整接口目录](docs/api/catalog.md)
- [逐步开发分工与验收](docs/development/roadmap.md)、[跨模块服务调用](docs/development/services.md)
- [Git提交与合并步骤](docs/development/git-workflow.md)、[算法和训练计划](docs/development/algorithms.md)
- [已实现接口的 OpenAPI](docs/api/openapi.json) 与 [生成的前端类型](frontend/src/types/api.d.ts)
- 前端页面在 frontend/src/views，接口封装在 frontend/src/api，共用路由、Pinia 和 Element Plus 消息组件。
- 后端六个模块在 backend/app/modules，共用 core、db 和 integrations。初始迁移含 35 张业务表、311 个字段，另有 Alembic 版本表。视图、存储过程、日志保护触发器留至对应业务开发。
- 需求 V0.5、设计 V0.3 及图集在原工作区 outputs，未纳入 Git。开发必需的[业务规则和AC验收](docs/requirements/business-rules.md)已整理进仓库。历史文档生成脚本保留在 _work，运行应用无需这些文件。

## 切换到 MySQL 8.4

1. 安装 Docker Compose，将根目录 .env.example 复制为 .env，填写两个不同的本地密码。建议使用随机字母和数字，避免连接串转义问题。
2. 在根目录执行 `docker compose up -d --wait`。MySQL 仅绑定 127.0.0.1 的 3307 端口，数据库为 ride。
3. 将 backend/.env.example 复制为 backend/.env。把 DATABASE_URL **替换**为示例中 mysql+pymysql 开头的连接串，填入 MYSQL_PASSWORD 对应的实际密码。保留 APP_ENV=development。
4. 重新执行初始化和启动命令。SQLite 数据不会自动迁移。停止容器用 `docker compose down`，数据保存在命名卷中。

SQLite 用于快速启动，锁竞争、并发接单和支付幂等须在 MySQL 上验收。请勿在前端环境变量或 Git 中放入真实密钥。

## 测试与提交

```sh
python scripts/dev.py --check
```

检查包括任务依赖/接口登记、Ruff、pytest、Prettier、Vitest、TypeScript 和生产构建。pytest 在临时 SQLite 数据库升级、测试并回滚。可选浏览器联调使用已安装 Edge 的电脑，在应用运行时另开终端，安装 `python -m pip install playwright` 后运行 `python scripts/smoke.py`。浏览器脚本使用本机空订单演示库。

功能分支从 dev 建立，通过 Pull Request 合回 dev。main 保留稳定演示版本。GitHub Actions 在 push 和 PR 时检查构建、类型同步和临时 MySQL 8.4 迁移。

D11 已接通随机森林训练、可信 JSON 模型和分段 ETA 回退，默认不启用模型。复现与真实评估见 [D11 随机森林 ETA](docs/development/d11-random-forest-eta.md)；合成测试达阈值但 RF MAE 略高于历史基准，真实道路效果待验证。

D12 已接通管理员算法实验创建/列表/详情、独立后台任务、三场景同种子派单对照、锁定独立测试的 RF/历史均速对比、路径正确性与完整轮性能测量。配置可信数据注册表并启动实验 worker 后执行；接口、逐行结果和 C11 交接见 [D12 算法实验](docs/development/d12-algorithm-experiments.md)。实验执行成功不代表全部指标达标，当前均衡等待改善目标和真实道路泛化仍未验收。

管理员可从首页的“算法实验”登记任务、查看版本与图表，并从原始记录复算指标。离线实验与运营报表分别统计。启动方式、截图和核对结果见 [C11 实验结果页面与报表核验](docs/development/c11-algorithm-runs.md)。

D90 的核心并发、模型回退、1000节点/5000边路径性能和跨进程时延验收见 [D90 验收说明](docs/development/d90-core-acceptance.md)。证据按 AC-01 至 AC-16 映射，自动化通过与算法未达目标、真实供应商和全组发布待验收项目分别保留。
