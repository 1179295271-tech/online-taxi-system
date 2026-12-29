# 技术栈与编码规则

## 语言与环境

| 部分 | 全组统一方案 | 依据 |
| --- | --- | --- |
| 后端 | Python 3.12.x 作为团队基线，FastAPI、Pydantic、SQLAlchemy 2 | backend/pyproject.toml 允许 >=3.12，CI 使用 3.12 |
| 前端 | TypeScript 5.9、Vue 3 单文件组件、Composition API、script setup | frontend/package.json，开启 strict |
| 构建 | Node.js 24.x，Vite 7，pnpm 11.25.0 | packageManager 与锁文件 |
| UI 和请求 | Element Plus、Vue Router、Pinia、Axios | 复用现有组件与请求封装 |
| 数据库 | MySQL 8.4，InnoDB、utf8mb4 | compose.yaml，正式联调和并发验收 |
| 快速预览 | SQLite | 便于启动，MySQL 上复验事务与生成列约束 |
| 迁移 | Alembic | 每次结构变更新增迁移 |
| 算法 | Python 自主实现 Dijkstra 和加权匈牙利，scikit-learn 训练随机森林 | 新增 ML 依赖时更新 pyproject 和锁文件 |
| 格式与测试 | Ruff、pytest、Prettier、Vitest、vue-tsc | 使用仓库脚本 |

VS Code 是编辑器，Agent 是辅助编码工具。业务实现统一使用上述语言。依赖实际版本由 requirements.lock 与 pnpm-lock.yaml 决定，成员不各自升级框架。安装与运行见根目录 README。Python 新版本可用于个人开发，但提交前通过团队基线 CI。

## 代码组织

- 后端按 app/modules/auth、passenger、driver、admin、order、intelligent 划分。router 只做 HTTP 参数、权限入口和服务调用，schemas 定义数据结构，service 处理业务，repository 按需封装查询，models 维护 ORM。
- 模块内部 Python 使用 snake_case、类名 PascalCase，公共函数写参数和返回类型。前端组件用 PascalCase.vue，变量用 camelCase，接口 JSON 字段保持 snake_case。
- 前端页面按 src/views 模块划分，请求集中到 src/api，角色与会话复用 stores/auth。复杂的地图、订单状态和金额显示组件复用实现。
- 公共能力统一在 core、db、integrations 和前端公共组件中扩展。不得在各模块复制登录、支付确认或计费逻辑。
- 前端普通列表、页面加载、空数据、失败、断线均有明确反馈。乘客和司机检查手机布局，管理员检查桌面布局。Vite 自动更新前端，后端修改后重启。

## 模块与事务边界

订单、指派、支付、账单、结算、优惠占用和业务事件由 D 的服务统一执行业务变更。C 的司机和管理页面通过对应接口发起命令。B 的乘客页面调用报价与订单接口。对外路径属于 /orders 并不意味着页面由 D 编写，详见接口目录。

跨模块函数调用使用已有 Session。外层业务命令建立事务，参与者 flush 后返回，避免中途 commit。外部地图、短信、支付网络调用不在长时间持有行锁时执行。支付结果未知按原请求键核实，不能简单回滚后新建扣款。

接单等事务遵循设计书的锁顺序，账户 → 司机 → 车辆 → 订单 → 活动 → 用户额度 → 支付记录，集合按 ID 排序。先检查数据依赖再逐次加锁，读取归属发生变化时回滚重试，不能反向补锁。新事务服务要写出锁顺序及冲突测试。

C 的资质、出车、规则配置服务只提交自身业务事务。若更新影响正在执行的订单、司机占用或退款，调用 D 的协调入口，在同一业务命令内提交对应状态和审计。

## 数据与精度

- ID 在接口中是字符串，数据库保留原有整数主键。未知金额、时长、司机返回 null。
- 金额使用 Decimal，从字符串构造。只有最终总额按 ROUND_HALF_UP 保留两位，预估和结算用同一锁定计价版本。
- 库内 DATETIME 统一存 UTC，HTTP 用带时区 ISO 8601，页面按 Asia/Shanghai。查询区间使用 [start,end)。
- 距离用米，时长用秒，算法边界转换单位。坐标写 coord_system，GCJ02 与 WGS84 明确转换后使用。
- 乘客自愿实名且不影响乘车；司乘提交实名材料后状态为 PENDING，司机资质审核、驾驶证、行驶证及车辆状态分别校验。演示账号 APPROVED 仅为开发样例。
- 状态日志、审计、支付与结算历史保留原记录。退款用独立流水，禁用和删除按已有外键与业务规则处理。

## 数据库与依赖更新

在自己的数据库运行迁移。修改 models 后生成新 revision，检查外键、默认值、索引、生成列和 downgrade，再执行 upgrade、check。已发布的 0001 不修改。并行 revision 合并前由 C 协调，不能只改版本号强行串联，按真实依赖顺序验证后生成必要 merge revision。

应用 schema 的字段数会随获准变更演进，当前 35/311 骨架测试需要随正当迁移更新。新增测试保持数据库隔离，测试之间不依赖前一测试修改的账户或会话。

新增依赖在 PR 说明用途。前端用 pnpm 更新 package.json 与锁文件，后端更新 pyproject 和 requirements.lock 并验证干净安装。避免手工合并锁文件，冲突时同步依赖声明后由安装工具重生成。

## API 与生成文件

先定义 schemas、成功和失败样例，调用者确认后再联调实现。接口路径、角色、枚举、单位发生变化时同步接口目录和消费者。OpenAPI 从已注册路由生成，尚未实现的规划不伪装成已可用接口。

在 backend 的项目虚拟环境执行 python -m app.export_api，再到 frontend 执行 pnpm run api。生成文件冲突时先解决路由和 schema 源码，然后重生成，不手改 api.d.ts。状态枚举也从后端类型生成。

## 测试与完成条件

每个功能覆盖成功、主要错误、角色/归属、必要重复请求与状态冲突。算法独立测试与模型评估另见 algorithms.md。资金和接单并发在 MySQL 8.4 上验收。

提交前运行 python scripts/dev.py --check 和 python scripts/check_team_plan.py。首次新增或变更 HTTP 接口同时验证 OpenAPI 与前端类型同步。涉及页面操作可运行浏览器 smoke 或按 PR 描述手动复现。新增功能的验收结果、命令、输入样例放 PR，CI 通过后合入 dev。

## Agent 任务约定

每次任务写任务 ID、负责目录、要实现的接口、依赖服务、成功与失败验收，要求先读根目录和对应 AGENTS.md。公共接口可调整，但要说明原因并同步受影响成员与文档，不增加未经确认的业务限制。Agent 完成后检查 diff、测试和迁移，再由成员提交并发起 PR。真实密钥、个人证件、本地数据库和大型训练产物不进普通 Git 提交。
