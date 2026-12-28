# 分工和联调

| 负责人 | 后端模块 | 前端入口 | 第一批可并行任务 |
| --- | --- | --- | --- |
| A | auth、core、integrations/sms | views/auth、stores/auth | 注册、验证码与实名，维护会话和权限依赖 |
| B | passenger、integrations/amap | views/passenger、api/passenger | 地图组件、选点、乘客联系人和预约表单 |
| C | driver、admin | views/driver、views/admin | 司机资料、出车和资质审核，维护车型、计价版本、优惠配置 |
| D | order、intelligent、workers、integrations/payment | views/order、api/order、api/intelligent | 报价、订单创建和状态迁移，提供服务端模拟依赖 |

后端模块均位于 backend/app/modules，前端路径均相对 frontend/src。先从 dev 建立 feature/模块-功能 分支，PR 合回 dev。main 保存稳定演示版本。公共配置由 A 协调，订单和支付状态统一由 D 的服务修改。C 发布新计价版本，D 读取并锁定订单所用版本。

## 第一条联调流程

1. B 和 D 先对齐 POST /quotes、POST /orders 的请求、响应和失败样例。当前 GET /demo/route 只用于页面预览，不能生成 quote_id。
2. D 和 C 约定接单、到达、开始、结束四个命令。对同一订单并发接单最多一人成功。司机拒绝或应答超时时保留改派记录。
3. 优先跑通即时单。再加入预约触发、WebSocket 订阅和测试支付。模拟计费只用载客观测值，接驾不计费。
4. 每个 PR 附带相关测试。多人都改迁移时先确认 alembic heads，合并前处理分叉。并发、事务和唯一占用在 MySQL 8.4 上验收。

## 接口和迁移维护

在 backend 激活虚拟环境，运行 python -m app.export_api。随后在 frontend 运行 pnpm run api。同次提交 docs/api/openapi.json 与 frontend/src/types/api.d.ts。前者只列已注册的接口，完整规划仍以设计说明书 V0.3 第 3.5 节为准。

新增字段先修改所属模块 models.py，在 backend 环境执行 python -m alembic revision --autogenerate -m "描述"，逐行检查生成的类型、默认值、外键、升级和回退，再执行 python -m alembic upgrade head 和 python -m alembic check。禁止对共享数据执行测试回滚。
