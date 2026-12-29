# 后端开发约定

统一 Python 3.12 团队基线、FastAPI、Pydantic、SQLAlchemy 2。具体依赖按 pyproject.toml 与 requirements.lock 安装，公共规范见 ../docs/development/standards.md。

使用 app/modules 下的六个子系统。router 定义 HTTP 入口，schemas 定义类型，models 管理 ORM，service 处理业务，repository 按需封装查询。复用 core.dependencies 的角色检查，业务服务另查对象归属、账户状态、资格与订单版本。

跨模块服务复用同一 Session，由外层业务命令提交事务。订单、司机占用、优惠、日志和结算保持一致。锁顺序、调用方向和接口所有权见 ../docs/development/services.md 与 ../docs/api/catalog.md。支付渠道适配器与订单确认服务分工明确，未知渠道结果通过原请求键恢复。

金额用 Decimal，最终 ROUND_HALF_UP 到分；接口 ID 和金额为字符串；UTC 存储，时刻带时区返回；距离米、时长秒。版本化规则不能覆盖历史订单，接驾及上车前等待不计费。

结构修改创建新 Alembic revision，已发布 0001 保留。验证升级、结构差异及必要回退，C 协调多 head，交易约束 D 复核。并发接单、支付与额度在 MySQL 8.4 测试。

实现新接口时同步登记、schema fixture、错误模型、导出的 docs/api/openapi.json 和 frontend/src/types/api.d.ts。暂未实现的路由不要返回虚假成功。当前模型、算法与业务任务详见 ../docs/development/roadmap.md。
