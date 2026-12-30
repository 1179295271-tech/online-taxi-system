# B08 分享、导出与乘客工单

负责人 B。对应 FR-10、FR-12、FR-24，覆盖 BR-11 和 AC-09。依赖 [B07](B07-order-reviews.md) 与 [C07](c07-service-tickets.md)。以下 API 使用 `/api/v1` 前缀。

## 乘客如何使用

1. 从“历史行程”打开本人的订单，展开“分享行程”，点击“生成分享链接”。复制完整链接给可信任的人。链接有效期固定为 24 小时。每条链接可以单独撤销。刷新订单后可在“有效分享”里撤销旧链接，不能再次查看原文。
2. 收件人无需登录。页面显示用车类型、进度、关键时间、到期时间和模拟标记。每 15 秒刷新一次，可手动刷新。切出标签页时清空数据，回来后重新查询。服务端在撤销或到期后的下一次请求即拒绝访问。已经收到的内容无法远程收回。
3. 到“历史行程”选日期、状态或用车类型，点击“筛选”，再选“导出 CSV”或“导出 PDF”。文件包括筛选范围内的所有页，超过 1000 条需要缩小范围。没有实际账单时费用留空。
4. 从订单详情进入“投诉与工单”，选择工单类型，填写 1 至 2000 字，可附一张不超过 5 MiB 的 JPG 或 PNG。提交后展开记录，查看进度或补充说明和证据。历史行程里的“我的工单”可跨订单按状态查询。已结单不能再追加。

| 订单详情中管理分享 | 访客看到的内容 |
| --- | --- |
| ![刷新后按编号撤销链接](b08/manage.png) | ![匿名行程进度与到期时间](b08/public.png) |

![按已应用条件下载两种格式](b08/export.png)

![本地演示订单的投诉提交、证据和追加记录](b08/tickets.png)

## 接口与权限

- `POST /orders/{id}/shares` 需要乘客会话和 `Idempotency-Key`。成功返回 201，包含 `share_id`、`url`、`created_at`、`expires_at`。沿用 D03 订单归属判断与行锁。按账号和请求键恢复首次结果，同键换订单为 409，失效后重放为 404，重试不会延长有效期。
- 新增 `GET /orders/{id}/shares?page=1` 用于跨刷新撤销。每页 20 条，仅返回有效记录编号和起止时间。`DELETE /orders/{id}/shares/{share_id}` 同时校验账号、订单、分享记录，重复撤销成功。前端不持久化分享原文。
- 链接使用站内路径 `/share#<token>`，片段不随 HTML 请求发送。访客页不读取登录凭据，取出片段后调用 `GET /shares/{token}`。错误、过期或已撤销均返回 404。响应仅允许指定字段，排除人员、地点、订单编号、轨迹、费用、评价、取消原因、投诉和证据。使用 `Cache-Control: no-store`。分享令牌相当于临时查看权限。部署时使用 HTTPS，并在反向代理、接入日志和监控中隐藏实际令牌路径，禁止记录响应体。
- `GET /orders/export?format=pdf&status=COMPLETED&from=2026-01-01T00:00:00Z` 或 `format=csv`。静态路径先于动态订单详情注册。只接受格式、`status`、`order_type`、带时区的 `from` 与 `to`。复用 D03 的按账号授权和下单时间左闭右开查询。客户端以北京时间解释日期，结束日期包含全天。未登录 401，非乘客 403，越权指定乘客或无效筛选 422。
- 导出只取订单号、下单时间、用车类型、状态、实际费用五列，在内存中生成。读取至多 1001 条，多出一条就返回 422 `EXPORT_LIMIT_EXCEEDED`，不静默截断。CSV 使用 UTF-8 BOM、逐格引号和危险前缀转义，覆盖制表、回车、换行、前置空白和全角公式符号。中文 PDF 每页 30 条，内嵌的 Trip Report 是 Noto Sans CJK SC Regular 的重命名字形子集，[授权说明](../../backend/app/modules/passenger/fonts/OFL.txt)随字体打包。修改报表文案时需检查新字形。
- 复用 C07 的 `POST /tickets`、`GET /tickets`、`GET /tickets/{id}` 与 `POST /tickets/{id}/events`。工单文字可能对关联方可见。通过 A 的 `POST /files` 上传 EVIDENCE，工单只传文件编号，下载仍需 `GET /files/{id}` 单独鉴权。页面拦截双击。C07 未提供提交幂等保证，断网时保留当前表单并提示先核对记录，禁止自动重发。仅行程中可申请异常终止，实际终止及退款由后续 D08 处理。

## 配置与验证

复用现有 trip_share、request_dedup 和工单表，无新增迁移。更新后按仓库 README 安装锁定依赖，包括 ReportLab。数据库中的分享表只存令牌摘要，幂等回执中的令牌单独加密。开发和测试首次创建时自动在私有目录生成密钥。生产环境各 API 实例需要在后端安全配置同一个独立的 `TRIP_SHARE_KEY`，缺失或无效时创建返回 503。可在后端虚拟环境用下列命令生成一次，密钥不得写进仓库或前端。

```sh
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

仓库根目录执行 `python scripts/dev.py --check`。后端虚拟环境在 backend 目录执行 `python -m pytest -qs tests/test_b08_sharing.py`，前端在 frontend 目录执行 `pnpm run test src/views/passenger/b08.test.ts`。在独立 MySQL 8.4 测试库按 CI 设置 APP_ENV=test 和 DATABASE_URL 后运行 `python -m pytest -q mysql_tests/test_b08_shares.py`，验证 5 个并发同键请求只创建一条记录。

本地 SQLite 测试库一次 1000 条 HTTP 导出测量，CSV 0.618 秒，PDF 0.429 秒，共 34 页。测量包括查询和文件生成，未计公网传输。各环境仍须按 10 秒目标复测。1001 条时两种格式均拒绝导出。

浏览器联调需要 Python Playwright 和 Edge，或通过环境变量 BROWSER_EXECUTABLE 指定 Chromium。只在新初始化的本地演示库运行。启动 `python scripts/dev.py` 后另开终端，在根目录执行 `python scripts/smoke_b08.py`。脚本会创建测试订单，模拟分享响应丢失，使用独立访客会话，刷新后撤销，再提交工单、下载证据、追加记录并检验两种导出。截图来自演示库，不含分享口令或真实个人材料。
