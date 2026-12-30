# D06 预约、指派应答与超时扫描

范围：预约建单、确定性基础派单、司机接拒单、30 秒应答超时与最终取消。当前 worker 使用 [D09 加权匹配和接驾路线](d09-weighted-dispatch.md)。

## B06 建单

1. `POST /quotes` 的 `departure_at` 为带时区的预约时刻。
2. 使用原报价调用 `POST /orders`，正文为 `{"quote_id":"…","type":"RESERVATION","appointment_at":"2027-01-02T08:00:00+08:00"}`，携带稳定的 `Idempotency-Key`。
3. 创建时必须在服务器当前时刻的 `[30分钟后,7天后]`，与报价出发时刻一致。MySQL 使用 DATETIME(3) 的毫秒精度复核；计价规则按预约出发时刻选取。
4. 初始 `SCHEDULED`；出发前 15 分钟转 `DISPATCHING`。最晚接单期限是预约出发后 10 分钟，即时单是创建后 5 分钟。开始前仍通过原取消接口和 `expected_version` 取消。

乘客创建、司机接单和派单均检查未结束订单的预计占用区间。每个区间各向前、向后扩展 10 分钟；两个扩展区间相交即冲突，相邻边界相等允许。因此前单预计结束至后单出发至少相隔 20 分钟。取消和完成订单不再占用；已结束待支付订单仍约束乘客即时建单，但不占用司机。并发创建通过乘客账户行锁串行复核。

## C04 指派

在线、审核通过、当班车辆可用、车型匹配、未占用且位置有效的司机进入候选。复用 C 的 `driver_eligibility.validate_locked`，提交时复核账户、最新审核材料和预约区间。GCJ02 位置采集和接收均不超过 15 秒且不在未来，生产禁用模拟位置。

基础策略按司机 ID 升序选择首位合格司机，保存 `D06_FIRST_ELIGIBLE_V1`、车型与位置时刻；这只是 D09 前的可追溯策略。`round_no` 是本订单的指派尝试序号。一次派单周期从创建到接单/取消；已拒绝和超时的司机在此周期排除，大厅及直接抢单同样排除。

`GET /drivers/me` 增加可空 `pending_offer`，仅返回本人有效指派的 `id/order_id/expected_version/deadline/appointment_at/origin/destination/estimated_fare`。司机工作台每 2 秒刷新、展示接拒单入口；卸载页面后停止刷新。

- 接受：`POST /orders/{order_id}/accept`，`{"expected_version":2,"offer_id":"…"}`，带稳定幂等键。
- 拒绝：`POST /offers/{offer_id}/reject`，`{"reason":"暂不便接单"}`，带稳定幂等键。指派 ID 为不可变目标，不另要求订单版本；旧指派返回 409，外人不可应答。相同请求键重放原订单快照，不重复推进。
- 超过 30 秒的拒绝按 `OFFER_TIMEOUT` 处理；超过最终期限则取消订单。应答期限为 `min(发出后30秒,最终期限)`。
- 拒绝/超时回 `DISPATCHING`，下一扫描尝试其他司机；没有可用司机则等待至最终期限。指派期间不能收车或切换车辆。

## 运行与事务

在 backend 虚拟环境执行：

```powershell
python -m alembic upgrade head
python -m app.workers --scan-orders --limit 100
python -m app.workers --scan-orders --watch --limit 100
```

`--watch` 每 2 秒开始一轮；若单轮超过 2 秒，结束后立即下一轮，不叠加进程。Ctrl+C 停止。允许多个独立 worker，重启后直接重新扫描数据库，无需内存任务恢复。`--limit` 是每阶段最多处理的订单数（1–1000），候选最多读取 1000 名在线空闲司机。D09 每批最多匹配 200 单和 200 名司机。

`schedule.scan(db, clock=…, limit=…, dispatch=True)` 可注入 UTC 时钟；触发和过期逐单提交，D09 计算后按批复核提交，各阶段重查，因此停机越过最终期限的预约同轮触发后取消。每次定时转换及派单前重新读取时钟，长扫描不沿用轮次起点的过期时间。锁顺序为排序账户→司机→车辆→订单→指派；关系变化回滚重试。MySQL 死锁/锁超时留待下轮，其他数据库故障直接报错。业务锁内无外部网络调用。

迁移 `d060001` 在指派表增加应答原因、PENDING 订单/司机生成列和两条唯一索引。每订单/司机最多一个有效指派；司机 pending 指针、订单 CAS 版本、日志和 Outbox 原子提交。历史指派永久保留；若旧数据已有重复 PENDING，迁移会失败，需人工核查后再升级，禁止删历史绕过约束。

## 验证

- SQLite HTTP 专项覆盖预约范围/时区/报价一致性、乘客缓冲区间、精确触发、重复扫描、本人应答、幂等、超时/取消释放、位置资格过滤。
- MySQL 8.4 专项覆盖 50 并发扫描只触发一次、50 并发指派唯一落库、一司机两订单占用竞争、超时与接/拒/取消竞态、预约并发创建及毫秒报价。
- 全量检查：`python scripts/dev.py --check`；MySQL：隔离测试库 `python -m pytest mysql_tests -q`，另验证迁移降级、升级和 `alembic check`。

D10 仍负责自动发布 Outbox；本任务写入事件事实，不宣称实时推送页面已经联调完成。
