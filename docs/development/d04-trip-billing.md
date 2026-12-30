# D04 到达、开始、结束和冻结账单

分支 `feature/D04-trip-billing` 从最新 `origin/dev a082756` 创建，复用已合入的 D03 幂等/事务、A 会话/实名、C 资格和 D02 计价服务。对应 FR-09/17/18/28/33、BR-07/08/09/12/13/15。当前 D04 实现和本地验证已交付，已同步 C05 并通过真实位置上传 HTTP 到冻结账单的数据库联调；C06/B05 页面与消费方评审待完成，任务保持 `in_progress`。

冲突修复：已先后同步 C04 和最新 `origin/dev afa45f2`（含 C05、B04、C10），保留各模块实现并重生成公共契约。新增回归校验覆盖 C04/C05/D04 接口同时存在，以及 C05 HTTP 位置上传使用真实 D04 观测服务、重传去重和账单冻结。

评审入口：[PR #17](https://github.com/1179295271-tech/online-taxi-system/pull/17)，目标分支 `dev`。

## 三个行程命令

| 接口（统一前缀 `/api/v1`） | 合法状态与结果 |
| --- | --- |
| `POST /orders/{id}/arrive` | ACCEPTED → ARRIVED，保存服务端 arrived_at |
| `POST /orders/{id}/start` | ARRIVED → IN_TRIP，保存 started_at，billing_status=OBSERVING；按当前开始时刻重新计算 SERVICE ETA，来源不可用时明确 UNAVAILABLE |
| `POST /orders/{id}/end` | 观测有效：IN_TRIP → WAIT_PAYMENT，billing_status=FROZEN，保存 ended_at、实际距离/时长和费用明细，同时释放司机执行占用；观测不足/异常：保留 IN_TRIP，billing_status=REVIEW_REQUIRED，记录原因和 BILLING_REVIEW 日志/Outbox，保留司机占用 |

仅当前履约司机可发命令；乘客/管理员 403、其他司机 404。必须使用 Bearer 会话、`Idempotency-Key` 和 `{"expected_version":4}`，版本取实时响应。客户端不能提交实际金额、开始结束时间、里程或累计距离。每个新业务操作使用新键，同一次超时重试保留原键和内容。

注意 `end` 返回 200 表示该命令结果已保存；页面必须检查返回的 `status` 和 `billing_status`，不能假定所有 200 都已结束。REVIEW_REQUIRED 无 actual_fare、fare_detail 或 ended_at，不会释放司机，也不会自动扣款。刷新详情可取得最新核查状态；继续采样或后续工单处理后使用新操作键与新版本。已保存的异常观测不能用修改同序号内容的方式抹掉。

三个命令复用 D03 `execute`：先争取幂等执行权，再按账户 ID 排序 → 司机 → 车辆 → 订单加锁、复核绑定和版本。版本条件更新、业务时刻、日志、Outbox、幂等结果和司机占用在同一事务提交。arrive/start 复核身份、资格、最新已有驾驶/车辆材料、出车与当班车辆；end 允许仍持有效会话的本人司机提交已有行程观测结算，避免后续资格变化使历史行程无法结束。

同键重复命令在版本检查前重放原 OrderDTO 和业务时刻；异内容或目标返回 IDEMPOTENCY_CONFLICT。新键在非法状态返回 STATE_CONFLICT，details 带订单、状态、版本。结束账单一旦冻结，再次新结束命令不能改写账单，后续支付由 D05 接入。

## C05 内部观测交接

实现入口为 `app.modules.order.observation.trip_observations`，类型边界为 `order.ports.TripObservationPort`。最新 dev 已合入 C05 的 `/drivers/me/locations` 接口，现已验证该 HTTP 接口调用真实 D04 服务（未注入替身），包括序号分配、同点重传、接收元数据、真实坐标累计和结束冻结。测试使用合成位置与真实数据库；浏览器定位、导航和支付完整页面流程仍待后续验收。

```python
receipt = trip_observations.record(
    db, order_id, driver_id, seq_no, position,
)
# C05 完成自己的位置写入后，由外层命令 commit；record 只 flush。
```

- C05 先校验会话、司机、出车/履约关系，按上述锁序锁定关系，再在同一 Session 中写 DriverLocation 并调用 record。不能先锁订单再反向取得账户/司机锁。
- `position` 是 D01 PositionDTO：坐标、coord_system、source、collected_at、received_at。received_at 必须来自服务器；不能从浏览器透传。默认 REAL 用 Haversine 几何计算相邻点距离，Decimal 保留毫米并累计，不用路线预估替代实际里程。
- `seq_no` 是服务器为该订单分配的稳定整数，从 0 递增。第一条是开始载客后的零点，累计距离为 0。网络重传复用同一序号与采样内容，重复只返回原收据，不重复累加。不同内容复用序号返回 OBSERVATION_CONFLICT；收到后应刷新序号/快照，不覆盖历史。
- 不允许把 started_at 之前的接驾点当载客样本；D04 不会把旧接驾位置改时间充当载客零点。新零点应在开始后 15 秒内采集，结束时最后一条观测距业务结束不超过 15 秒。
- 教学质量阈值明确放在 observation.py：相邻有效采样间隔不超过 30 秒（匹配既定 5 秒上传周期）、速度不超过 60 米/秒、未来时刻容差 5 秒、接收延迟不超过 15 秒。阈值用于标记待核查，不是对真实城市定位精度已验证的结论。C05 对齐采样周期后可共同调整，不能静默删除异常点或以零距离代替未知。
- 序号缺口、非递增采样时间、距离回退、坐标系或来源变化、异常速度、延迟/未来采样会保存 SUSPECT 证据并发出 billing_review_required 事件。位置逐点不推进订单状态版本；结束核查命令推进版本并留日志。
- 可选 `trusted_cumulative_m: Decimal` 仅供开发/测试进程内可信模拟器；source 必须 SIMULATED，生产拒绝，不能把同名字段加入浏览器 LocationUploadRequest。REAL 始终通过坐标计算，首点模拟累计也必须为 0。报价和观测模拟标记分别可见。
- record 按 `(order_id, seq_no)` 去重，摘要保留采样坐标/来源/时刻/模拟输入；接收重试时刻不进入摘要。finalize 在订单锁内复核全部观测与边界，缺失、历史元数据缺失和异常都返回 SUSPECT，不自行提交事务。

返回收据包含 seq_no、quality、cumulative_m、replayed。finalize 返回 Decimal 距离/载客时长、来源、质量与原因；只有 VALID 可冻结。实际时长取服务端 started_at 至 ended_at，接驾和上车前等候完全排除。载客后的等候属于载客时间。

## 计价与展示

结束使用下单 route_quote 中锁定的 PricingSnapshot，复用 FareService 和 ROUND_HALF_UP，不读取后来发布的当前计价。费用与明细、实际距离/时长、结束时间一次冻结，预估仍保留。OrderDTO 追加默认字段 billing_status、billing_review_reason、observation_source；simulated 在教学路线或模拟观测时均为 true。服务 ETA 更新不修改原报价费用。

原课程例子 `13km / 32min = 27.60` 包含 5.00 优惠：8 + (13−3)×1.8 + (32−10)×0.3 − 5 = 27.60。D04 测试验证同一 FareService 的该算例；当前 D03 尚不接受优惠建单，无优惠即时单对应 32.60。带优惠版本的结束请求返回 PROMOTION_UNAVAILABLE，优惠占用/结束复核留 D07，不能未占用就减掉 5 元。

前端 `src/api/order.ts` 提供 arriveOrder/startOrder/endOrder，参数保持 ID 字符串、OrderCommand 与原幂等键。C06 页面对 REVIEW_REQUIRED 显示核查原因并保留行程；B05 读取 WAIT_PAYMENT/FROZEN 后接 D05 支付。实际款项、司机收入和支付确认不属于本次实现。

## 迁移和验证

新迁移 `d040001` 接在 `d030001` 后，单 head。ride_order 增加 billing_status、billing_review_reason、service_eta_json；trip_sample 增加 coord_system、received_at、input_digest。共 39 张业务表、338 列。已有 IN_TRIP 标记 LEGACY_OBSERVATIONS 待核查，已有实际账单标为 FROZEN，不伪造历史接收时间或摘要。

验证命令：

```sh
python scripts/dev.py --check
python scripts/check_team_plan.py
# 仅对独立临时 MySQL 8.4 测试库设置 DATABASE_URL 和 APP_ENV=test 后：
cd backend
.venv/Scripts/python.exe -m pytest mysql_tests -q
```

Linux 使用 `.venv/bin/python`。同步最新 C05/B04/C10 后默认检查已通过后端 386 项、前端 51 项，包括 D04 22 项 HTTP/服务测试，Ruff、Prettier、TypeScript 与生产构建。MySQL 8.4.0 共 8 项并发测试通过，其中 D04 覆盖 50 个同键结束重放一份账单/一次事件、10 个不同键结束仅一次冻结、重复样本不重复累计、观测/结束竞态保持账单与样本一致。SQLite/MySQL 均验证 upgrade、Alembic check、回退及再升级；CI 增加 D04 迁移单步往返。测试仅使用合成数据和独立临时数据库。

未完成：浏览器定位/导航完整流程、C06/B05 页面接入、异常工单核查完成入口（D08）、优惠结束复核（D07）、支付（D05）。这些依赖保持原任务归属，D04 不将其标记已验收。
