# B07 完成订单评价与司机评价服务

负责人 B，覆盖 FR-11、FR-19。依赖 [B05 账单与完成状态](B05-passenger-payment.md)，复用 D 的订单归属和完成状态检查，向 [C06 司机端](c06-driver-fulfillment.md) 提供评价查询。接口前缀为 `/api/v1`。

## 页面和恢复流程

1. 乘客在历史行程中打开本人订单。只有 `GET /orders/{id}` 同时返回 `COMPLETED` 和 `review_status=AVAILABLE` 才有“评价本次行程”入口。等待支付、行程中、取消和固定演示样例均不可提交。
2. 选 1 至 5 星，按需填写文字。提交中禁止再次点击。文字会展示给本次司机，页面提示避免填写个人信息。浏览器不把评语写到持久存储。
3. 成功后显示“已评价”并重新查询订单。若网络超时，先查询订单。服务端已收到时按 `SUBMITTED` 恢复，仍可评价时允许在当前页面重试原请求。刷新整个页面会丢弃草稿并以服务端状态为准。更换账号或订单会清除表单并忽略旧响应。
4. 司机在主页选择“我的评价”。`/driver/reviews` 展示全量平均分、评价总数、更新时间及按新到旧排列的文字和星级，时间按北京时间显示。点击“刷新评价”重读第一页。列表只显示服务端返回的纯文本，退出账号后不保留列表。

## 手机端联调截图

同一笔演示行程，使用测试支付。乘客提交 4 星和评语，司机刷新后收到 1 条评价，平均分为 4.00。

| 乘客填写评价 | 提交后刷新订单 | 司机查看评价 |
| --- | --- | --- |
| ![乘客选择四星并填写文字](b07/bill.png) | ![已评价，入口关闭](b07/done.png) | ![司机收到一条四星评价](b07/reviews.png) |

## HTTP 契约与样例

**API-035** · `POST /orders/1001/reviews`。乘客会话必须携带 `Idempotency-Key`，例如 `b07-review-a1`。评分必须是 1 至 5 的整数。可省略文字，首尾空白会被去掉，最多 1000 个 Unicode 码点，空串按 `null` 处理。请求不能指定司机、乘客或订单状态。

```json
{"score":5,"content":"司机准时到达，行车平稳。"}
```

首次提交与同键同内容重放均返回 HTTP 201，评价编号相同。每个响应有自己的追踪号。

```json
{"data":{"review_id":"81"},"trace_id":"b07-example-1"}
```

同一订单换键再次提交返回 HTTP 409。客户端刷新详情即可恢复。

```json
{"error":{"code":"REVIEW_ALREADY_EXISTS","message":"该行程已评价，不能重复提交","details":null,"trace_id":"b07-example-2"}}
```

| 情况 | 结果 |
| --- | --- |
| 非本人订单、订单不存在 | 404 RESOURCE_NOT_FOUND |
| 订单未完成 | 409 STATE_CONFLICT，含当前状态和版本 |
| 同一账号与键，订单或规范化内容不同 | 409 IDEMPOTENCY_CONFLICT |
| 并发请求仍在处理 | 409 REQUEST_IN_PROGRESS，允许重试原请求 |
| 无有效会话、角色错误、参数不合法 | 分别返回 401、403、422 |

**API-021** · `GET /drivers/me/reviews?page=1&page_size=20`。服务端从当前司机会话查本人档案，拒绝传入 `driver_id` 等额外查询参数。页码从 1 开始，每页默认 20 条、最多 100 条。HTTP 200 样例为

```json
{
  "data": {
    "items": [{"review_id":"81","score":5,"content":"司机准时到达，行车平稳。","created_at":"2026-12-30T08:00:00Z"}],
    "page": 1, "page_size": 20, "total": 1,
    "average_score": "5.00", "rating_version": "mean-v1", "rating_updated_at": "2026-12-30T08:00:00Z"
  },
  "trace_id": "b07-example-3"
}
```

列表不包含乘客身份、联系电话、订单编号、起终点或其他司机的记录。无评价时 `items=[]`、`total=0`，均分和更新时间均为 `null`。按 `created_at DESC, id DESC` 排序。

## 事务与平均分 mean-v1

- `app.modules.passenger.reviews.ReviewService.submit` 先用账号、动作和请求键占用幂等记录，摘要包含目标订单、评分和规范化文字。复用账户会话检查、D 的 `owned` 及订单行锁。按账号、司机档案、订单、评价的顺序检查和加锁。订单归属与完成状态在锁内复核，已有唯一索引 `uq_review_order` 约束每单至多一次。
- 在同一事务内写评价、司机评分与档案版本、幂等回执和订单变更通知。失败整体回滚。通知不带评论和评分，幂等回执只保存评价编号。订单、支付及结算事实保持不变。复用原表和索引，无迁移或新增依赖。
- 每单等权，全部星数之和除以有效评价数，用 Decimal 四舍五入到两位小数。无文字的评分同样计入，司机档案初始分不参与。例如 5 星与 2 星得到 3.50 分。持有司机档案锁时以当前读计算，评价提交事务生效后刷新即可见。
- `ReviewService.list_for_driver` 在本人范围内计算统计值，分页只限制明细。`rating_updated_at` 为最近一条计入评价的创建时刻。若将来引入时间窗口、权重或其他排除规则，需要更新 `rating_version` 并与司机端同步。

## 复验

在仓库根目录执行 `python scripts/dev.py --check` 和 `python scripts/check_team_plan.py`。后端专项为 `tests/test_b07_reviews.py`，前端专项为 `src/views/passenger/b07.test.ts` 和 `src/router/access.test.ts`。

- 按项目说明在独立演示库初始化并启动前后端，安装 Playwright 和浏览器后，在另一终端执行 `python scripts/smoke_b07.py`。使用无历史评价、已收车的演示司机。脚本运行真实的 B05 测试支付流程，生成一笔已完成订单，验证双击、断网同键重试、成功响应丢失、刷新恢复、司机查看和文本转义。覆盖 320、390、820 和 1280 像素宽度。
- 并发用例只在一次性 MySQL 8.4 测试库执行。按 CI 设置 `APP_ENV=test` 和 `DATABASE_URL`，在 backend 目录的虚拟环境运行 `python -m pytest mysql_tests/test_b07_reviews.py -q`。两个乘客分别评价同一司机的不同订单，交错重放并检查平均分和重复提交。

## 本地验证记录

基于 `dev` 的 `1668b9b` 在 `feature/driver` 验证。全量检查通过，后端 459 项、前端 101 项，前端生产构建成功。独立 MySQL 8.4 测试库的 21 项用例通过。B01 至 B05 和 B07 浏览器脚本通过，另验正常提交、司机刷新失败后重新加载及退出登录。任务表、接口目录以及主接口、C01、D01 三套生成契约与类型已复核。
