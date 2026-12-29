# C02 车型、计价与小型联调种子

任务 C02（负责人 C，前置 C01）。依据设计书 V0.3、需求 V0.5 的 FR-22、FR-25 与 AC-15 计价样例。本任务只做“可用车型目录 + 一套不可变计价版本 + 读取服务”；后台完整配置（新增/停用车型、发布调价、优惠）在 C08 继续。

## 交付内容

| 内容 | 位置 |
| --- | --- |
| `RuleCatalogService` 实现（vehicle_types / pricing_at / pricing_version） | `backend/app/modules/admin/service.py` |
| 接口 `GET /api/v1/vehicle-types`（已登录乘客/司机可读，只返回启用车型） | `backend/app/modules/admin/router.py`（catalog_router）并注册于 `backend/app/main.py` |
| 开发种子：DEMO 车型 + 计价版本 version_no=1 | `backend/app/seed.py` |
| 契约与测试 | `backend/tests/test_c02_catalog.py` |
| 接口目录状态 API-065 → implemented | `docs/api/catalog.json`（`scripts/render_team_plan.py` 重生成 catalog.md/roadmap.md） |

## 读取服务（给 D02 报价 / B03 页面）

```python
from app.modules.admin.service import PricingRuleUnavailable, rule_catalog

rule_catalog.vehicle_types(db)                       # -> list[VehicleTypeDTO]（仅启用，按 id 升序）
rule_catalog.pricing_at(db, vehicle_type_id, when)   # -> PricingSnapshot（按出发时刻选生效版本）
rule_catalog.pricing_version(db, pricing_rule_id)    # -> PricingSnapshot（按规则 id 取历史版本）
```

- 返回类型是 C01 的 `VehicleTypeDTO` 与 D01 的 `PricingSnapshot`（同一 Session，只读，不 commit）。
- `pricing_at`：在 `effective_at <= departure_at` 且（`expires_at` 为空或 `> departure_at`）的版本里取 `version_no` 最大者；`departure_at` 可带时区，内部统一转 UTC-naive 再比较。找不到抛 `PricingRuleUnavailable`（`LookupError`），调用方按“规则不存在 → 预估费不可用”处理，不要伪造价格。
- `pricing_version`：按规则 id 取快照；不存在或 id 不合法抛 `PricingRuleUnavailable`。
- `promotion_version` 属优惠活动（C08 实现），本轮未提供。
- 名额预留、锁定与核销始终由 D（D07）执行；C 只读快照。

## 种子数据（幂等）

- 车型：`VehicleType(code="DEMO", name="模拟快车")`（已存在则复用，不覆盖）。
- 计价版本：`version_no=1`，AC-15 测试价：起步费 8.00 元含 3 公里 / 10 分钟，超出部分 1.80 元/公里、0.30 元/分钟；`effective_at = 2026-01-01 00:00 UTC`，`expires_at` 为空（长期有效）。
- 幂等：`seed()` 可重复执行——已存在的车型与规则版本不重复插入、不覆盖；不改动已有订单或其他数据。首次初始化用 `python -m app.seed`（见 README）。

## 接口

`GET /api/v1/vehicle-types`（API-065）

- 鉴权：已登录乘客或司机（ADMIN 返回 403 FORBIDDEN；未登录 401 SESSION_EXPIRED）。
- 响应：`{"data": [{"id": "1", "code": "DEMO", "name": "模拟快车", "enabled": true}], "trace_id": "..."}`；停用车型不返回；空目录返回 `data: []`。
- 不提供分页/过滤参数：目录很小且只含启用项；如需后台筛选走 C08 的 /admin/vehicle-types。

## 验证命令与结果

```sh
cd backend
.venv/bin/python -m pytest tests/test_c02_catalog.py -q
.venv/bin/python -m app.export_api        # 更新 docs/api/openapi.json
cd ../frontend && pnpm run api            # 更新 src/types/api.d.ts
cd .. && python scripts/dev.py --check
```

- `tests/test_c02_catalog.py`：种子幂等（重复 seed 不产生第二套规则）、AC-15 价格字段、按出发时刻选版本/过期不可用、规则 id 查询、未登录 401、司乘 200 只含启用车型、管理员 403、停用车型隐藏。
- 干净数据库迁移可运行：conftest 的 `alembic upgrade head → check → seed ×2` 与 CI MySQL 8.4 job 均覆盖；C02 未新增表或迁移。

## 待确认

- D02/D11 消费方确认 `pricing_at` 时间段语义（effective_at 含、expires_at 不含）与时间口径。
- B03 确认 `GET /vehicle-types` 字段（C01 `VehicleTypeDTO`：id/code/name/enabled）。

评审见 [PR #9](https://github.com/1179295271-tech/online-taxi-system/pull/9)，B03/D02 确认后把 C02 状态更新为 done。
