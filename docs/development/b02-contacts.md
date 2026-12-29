# B02 联系人维护与资料入口（FR-03）

在 `feature/driver` 上实现；前置 A01/B01。调用 A 的会话、`GET /me` 和 `/profile` 页面，不复制认证、资料编辑或实名审核。A03 上线后沿用其公共资料入口。

## HTTP 契约

路径均相对 `/api/v1`，Bearer 会话，乘客本人。`Contact` 维持原 GET 的 `{id: string, name: string, phone: string}`。

| 操作 | 请求 | 成功响应 data |
| --- | --- | --- |
| GET /me/contacts | 无 | 200，Contact[]（可为空） |
| POST /me/contacts | ContactInput | 201，Contact |
| PATCH /me/contacts/{id} | ContactInput 完整表单 | 200，Contact |
| DELETE /me/contacts/{id} | 字符串 id | 200，true |

新增和编辑仅接收 `name`、`phone`。去首尾空白后姓名 1–64 字符、手机号符合项目现有 `^1[0-9]{10}$`；不接受账户 ID 等额外字段。示例：

```json
{"name":"测试联系人","phone":"13800000001"}
```

创建成功样例：

```json
{"data":{"id":"12","name":"测试联系人","phone":"13800000001"},"trace_id":"example"}
```

非法输入样例（422）：

```json
{"error":{"code":"INVALID_ARGUMENT","message":"请检查输入字段","details":[["body","phone"]],"trace_id":"example"}}
```

未登录/会话失效 401，其他角色 403；不存在或不属于当前乘客的资源统一 404，避免泄露其他乘客数据。编辑成同账户另一条完全相同的联系人时返回 409 `STATE_CONFLICT`。

## 重复请求与数据边界

- 同账户相同规范化姓名与手机号的重复新增返回原记录；同手机号不同姓名允许共存，不同账户完全隔离。
- 后端在同一事务中先锁账户，再读取联系人。MySQL 使用行锁与当前读；SQLite 先获取写锁。新增、编辑、删除遵循同一锁顺序，不修改其他业务表结构。
- 删除后重复删除返回 404，不产生额外业务修改；未确认的网络结果应刷新权威列表。前端同一时间仅执行一个写请求，并保留失败表单。
- 未增加联系人数量限制或新数据库字段。编辑 `PATCH` 是为完整维护补齐的接口（API-076），请在 PR 联合确认。

## 验收操作

1. 用乘客演示账号进入首页 → 管理紧急联系人。
2. 新增、重载页面、编辑手机号、取消删除、确认删除；非法手机号应有提示，空列表正常。个人资料与实名状态链接进入公共资料页。
3. 尝试以司机/管理员身份访问 `/passenger/contacts`，应回到相应首页；直接调用 API 也应拒绝。
4. 运行 `python scripts/dev.py --check`，并核对生成接口文件。可在独立演示库启动 `python scripts/dev.py`，另开终端执行 `python scripts/smoke_b02.py`（安装 Playwright，默认 Edge）。
5. 本地 SQLite 验收不能代替 MySQL 正式联调。任务保持进行中，待 PR 检查和组内验收后标记完成。
