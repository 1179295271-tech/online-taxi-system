# 提交、同步与合并步骤

一人负责一个模块，每个可验收的小功能建立一条分支。长期模块分支可作个人整合，但给 dev 的 PR 按任务编号拆分。dev 保存四人可联调版本，main 保存通过阶段验收的版本。

## 开始任务

先确认 git status，没有未保存的改动后同步。不要丢弃自己或组员的改动。

```sh
git switch dev
git pull --ff-only origin dev
git switch -c feature/A02-sms-register
```

其他成员把 A02 换成自己的任务 ID。所有分支从同一阶段 dev 开始。无需在每次任务中重复初始化项目，迁移或依赖变化时按 README 更新。

## 一次任务的提交顺序

1. 提交契约与 fixture，写明输入、输出、错误、权限及依赖。跨模块消费者参与确认。
2. 提交后端服务、路由、测试和必要迁移。接口未实现前，契约可仅存在于模块 schemas 与测试 fixture。
3. 提交本模块前端页面、API 封装和交互。若任务是算法/数据基础，则提交相应命令与结果说明。
4. 联调后补验收，重生成 OpenAPI/TypeScript。小任务可在一个 PR 中以多个 commit 完成，无需每个文件都开 PR。

以下是提交示例，文件路径按实际修改选择。

```sh
git status
git add backend/app/modules/auth backend/tests
git commit -m "feat(auth): A02 实现测试短信与注册校验"
git push -u origin feature/A02-sms-register
```

只添加本次任务文件，排除 .env、证件、数据库与其他人的本地修改。

## 发 PR 到 dev

标题含任务 ID 和功能，描述对应 FR/BR/AC、接口变更、依赖、验证结果。任务未达验收时使用 draft PR 或标记待联调。通用示例修改 .github/pull_request_template.md。

PR 至少由一名其他成员检查，跨模块接口由主要调用方参与。检查重点是能否按步骤跑通、服务职责是否重复、归属和状态是否正确、迁移是否可升级、生成类型是否匹配。

## 同步后再合并

协作分支采用 merge 同步 dev，减少重写已共享历史。可以在 PR 开发过程中多次同步。

```sh
git fetch origin
git switch feature/A02-sms-register
git merge origin/dev
python scripts/dev.py --check
python scripts/check_team_plan.py
git push
```

有冲突时逐项处理源码与 migration，生成文件重新生成。禁止用一方整文件覆盖来消掉订单逻辑、状态或表结构冲突。依赖锁文件先合并声明再用工具重生成。测试通过再在 GitHub 合并。

## 每次合并后的集成

PR 合到 dev 后，其他人拉取 dev 并同步自己的任务分支。由该任务的联调负责人按 roadmap 验收一条流程。完成一个里程碑就把任务状态和实际 PR 链接更新到 tasks.json、roadmap.md，并保存验收结果。

main 的发布从通过验收的 dev 建 PR，组内确认后打阶段标签，例如 v0.1-instant-flow。分支保护与 required checks 需在 GitHub 设置里实际启用，仓库中的工作流文件不会自动开启保护。当前是否已启用保护不作为本计划假设。

## 接口与数据表变更

变更前在 PR 说明受影响人和旧/新行为，尽量追加可选字段保持消费者兼容。不能兼容的改动在同一轮提供迁移和调用方修改。模型文件和数据版本变化也需要回滚方式。

对新迁移运行升级、Alembic check、必要回滚与再次升级。已有业务数据用测试副本验证，不在共享库清空数据。多人产生 heads 时由 C 协调实际依赖，检查后合并 revisions。

## 本次交付分支说明

此规范从 origin/dev 创建为 docs/team-development-plan，只包含规范、任务与检查工具。新版单栏登录页提交 4104f6c 在 feature/project-bootstrap，可独立 PR 合入 dev。本地 .vscode/settings.json 的个人改动保留，不随本次提交。
