# 后端开发约定

使用 app/modules 下的六个子系统。router.py 定义路由，schemas.py 定义对外数据结构，models.py 管理 ORM 映射。复杂规则放 service.py，重复查询按需提取到 repository.py。复用 core.dependencies 的角色校验，另行校验对象归属。

应用按 UTC 保存时间。使用 Decimal 计价，只在最终结果按 HALF_UP 保留两位。写订单、支付和结算的入口由 D 维护，禁用模拟结果推进正式支付。建单、接单、结束和支付按第 3.5 节使用幂等键与版本号。变更数据库需要新迁移，不修改已经发布的 0001。
