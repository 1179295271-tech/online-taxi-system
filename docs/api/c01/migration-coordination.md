# C01 数据库迁移协调方式

依据 docs/development/standards.md（数据库与依赖更新）、docs/api/d01/state-and-transactions.md 与 scripts/dev.py。C 是迁移多 head 的协调人，D 复核交易约束。

## 现状

- 已发布迁移：`backend/migrations/versions/0001_initial.py`（35 张表、311 个字段）。**已发布的 0001 不修改**。
- 测试与 CI：backend/tests/conftest.py 会自动 `alembic upgrade head` → `alembic check` → `seed()` 两次（幂等）→ 测试结束 `downgrade base`；CI 另有 MySQL 8.4 临时库执行 `upgrade head → seed ×2 → downgrade base`。
- C 主要维护的表（后续变更由对应任务负责）：driver_profile、vehicle、qualification_submission、driver_location、driver_shift、vehicle_type、pricing_rule_version、promotion、promotion_version、service_ticket、ticket_event、audit_event。
- **C01 不新增或修改表结构，不产生迁移**；本轮只冻结字段含义与枚举取值（见 README 字段约定）。

## 一次结构变更的流程

1. 在功能分支修改 `backend/app/modules/**/models.py`。
2. 生成新 revision（不要手写版本号凑数）：
   ```sh
   cd backend && .venv/bin/python -m alembic revision --autogenerate -m "C07 ticket version"
   ```
   （Windows 用 `.venv\Scripts\python.exe`）
3. 人工检查 revision：外键名、server_default、索引唯一性、生成列/STORED 表达式（MySQL 方言）、`downgrade()` 是否可逆。
4. 本地验证（SQLite 快 + MySQL 8.4 复核约束）：
   ```sh
   .venv/bin/python -m alembic upgrade head
   .venv/bin/python -m alembic check          # 模型与迁移无差异
   .venv/bin/python -m alembic downgrade -1   # 回退一步
   .venv/bin/python -m alembic upgrade head
   .venv/bin/python -m pytest -q
   ```
5. PR 描述写清：受影响的人、旧/新行为、是否向后兼容、验证命令与结果；不兼容改动需同轮提供迁移和调用方修改。
6. 合入 dev 前 C 确认 `alembic heads` 只有一个 head；CI 的 MySQL job 必须通过。

## 多 head / 并行 revision 协调

- 两人同时从 dev 各生成 revision 时会出现多个 heads。合并前由 C 协调：
  ```sh
  .venv/bin/python -m alembic heads
  ```
- **不要只改版本号强行串联**，也不要把不相关的 revision 互相改写。按真实依赖顺序检查后，用 merge revision 归并：
  ```sh
  .venv/bin/python -m alembic merge -m "merge c0x and d0y heads" <rev_a> <rev_b>
  ```
  再在 SQLite 与 MySQL 8.4 上执行 upgrade/check/downgrade 验证。
- 冲突处理原则：模型与迁移同时改；禁止整文件覆盖一方逻辑；共享库不做清空操作，测试用独立临时库（conftest 与 CI 已隔离）。
- 生成列、唯一约束与并发写入（如 dispatch_offer、payment_record）变更由 D 复核交易约束后再合并。

## 具体待评审点（本轮不动表）

- **工单处置乐观锁**：service_ticket 现有字段无 version 列，C01 决定用 `expected_status` 条件更新 + Idempotency-Key（不新增列）。如评审认为需要版本号，由 C07 提 migration 增加 `version` 列（默认 0），并同步 ResolveTicketRequest 契约与前端类型。
- **审核版本冲突**：qualification_submission 已有 `(account_id, material_type, version_no)` 索引与 version_no；审核命令按 version_no + PENDING 做条件更新，不需要新增列。
- **司机档案/车辆**：driver_profile.qualification_status 与 vehicle.approval_status 的枚举取值（PENDING/APPROVED/REJECTED）与 C01 契约一致，无结构变动。
