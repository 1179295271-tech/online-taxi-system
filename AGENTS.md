# 注意事项

1. 每次改完之后都必须创建一个对应的 Git commit，以便后续追踪和回滚。
2. 每次改动后，都必须编写或更新相关测试，并在交付给用户前，确保所有验证和测试全部通过。

## 协作开发

从 dev 建立独立功能分支。模块归属和公共接口更新流程见 docs/development/team.md。按职责读取 backend 和 frontend 下的 AGENTS.md。变更后在仓库根目录执行 python scripts/dev.py --check，并按变更范围补充联调测试。保留本地 outputs 和 _work 的历史成果。禁止提交环境密钥、私人资料或本地数据库。
