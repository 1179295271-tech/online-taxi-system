# 全组开发约定

1. 每次完成改动后创建对应 Git commit，便于追踪和回滚。提交前检查差异，只添加本任务文件。
2. 每次功能改动编写或更新相关测试，交付前通过适用测试。纯规范修改验证链接、任务依赖与生成目录。
3. 开发前阅读 [团队入口](docs/development/README.md)、[编码规则](docs/development/standards.md) 和前后端对应 AGENTS.md。
4. 从最新 dev 建立短功能分支。任务编号、依赖和验收见 [分阶段计划](docs/development/roadmap.md)，通过 PR 合回 dev。
5. [接口目录](docs/api/catalog.md) 定义唯一后端负责人和调用方，完整 HTTP 类型来自模块 Pydantic schemas，OpenAPI 与前端类型同次提交。
6. 订单、支付、占用、账单、优惠核销和日志的业务事务由 D 协调。跨模块复用 [内部服务](docs/development/services.md)，不复制相同规则。
7. 修改公共接口、迁移或共享文件时同步受影响成员和契约。保留本地 outputs、_work 和其他人的未提交改动。
8. 不提交真实密钥、私人材料、本地数据库及大型训练产物。模型数据使用版本 manifest 与约定存储。
9. 提交前运行 python scripts/dev.py --check。该命令包含任务与接口登记检查，算法和并发补充执行相应测试。
10. 未实现功能、拟定性能与模型指标要明确状态。不得把模拟预填成绩或纯页面当成完整业务验收。
