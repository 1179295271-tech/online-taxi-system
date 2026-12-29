# A01 认证、短信与私有文件联调契约

A01 对应 FR-01 至 FR-03。已接通的登录、退出、当前账户与健康检查使用 `/api/v1` 前缀。短信和文件的 HTTP 实现分别在 A02、A03 交付。本阶段用 [JSON 样例](../../backend/tests/fixtures/a01.json) 和 [Python 协议](../../backend/app/modules/auth/contracts.py) 替代未接通的提供方。

## 当前身份与会话

| 调用方 | 接入点 | 可验证的行为 |
| --- | --- | --- |
| B 乘客页面与服务 | HTTP 发送 Bearer 凭据。后端路由使用 `Depends(require(Role.PASSENGER))` | 本人 ID 取自认证结果。司机访问乘客联系人返回 403。 |
| C 司机与后台 | 司机使用 `require(Role.DRIVER)`，后台使用 `require(Role.ADMIN)` | 角色检查后另行核实司机归属或具体审核授权。 |
| D 订单与调度 | 注入 `User` 与 `DB`，在业务命令中调用 `IdentityService.current_user(db, principal)` | 得到字符串 account_id、role、identity_status，并在当前事务中复核会话及账户。外层命令负责提交。 |

`current` 从 Bearer 凭据解析账户和会话，`require` 检查允许的角色。`IdentityService.require_active` 返回经复核的 Principal。业务规则明确要求实名时，`require_identity` 检查 APPROVED，其他状态返回 403 / IDENTITY_REQUIRED。该方法由具体用例选择调用。各角色登录与读取本人资料的测试可直接复用 [现有用例](../../backend/tests/test_framework.py)。

成功 JSON 包含 data 和 trace_id。失败 JSON 包含 error.code、message、details、trace_id，响应头 X-Trace-Id 与正文一致。输入错误的 details 为字段位置列表，例如 `[["body","phone"]]`。无额外信息时为 null。凭据错误返回 401 / INVALID_CREDENTIALS，凭据缺失、过期或已退出返回 401 / SESSION_EXPIRED，账户停用或会话版本失效返回 401 / SESSION_REVOKED，角色不符返回 403 / FORBIDDEN。数据库不可用时健康检查返回 503 / DATABASE_UNAVAILABLE。

## 短信与文件的测试替身

- **A02 注册短信**。使用 sms_request 和 sms_success 构造申请与响应。SmsPort.send 接收申请与服务端生成的验证码，渠道不可用时抛出 503 / PROVIDER_UNAVAILABLE。业务服务限制同一手机号和用途至少间隔 60 秒，频繁请求使用 sms_limited。验证码有效期 300 秒，VerificationService.consume 按手机号、用途、挑战及验证码校验，消费与创建账户使用同一事务。
- **C03 / C07 材料审核**。上传使用 multipart 文件，服务端检查可解码的 JPG 或 PNG，最大 5 MiB，返回 file_uploaded 中的元数据。材料提交先用 get_owned 验证本人归属及用途。读取时用 open_authorized 校验本人或审核员与所办事项的授权关系，返回带正确 MIME 的二进制流。未获得读取权限与文件缺失使用同一 file_unavailable 响应。
- **测试方法**。在调用方测试中向待测服务注入实现相应 Protocol 的替身。读取成功可用 `contextlib.closing(io.BytesIO(image_bytes))` 返回已知测试图像。越权或缺失用 `BusinessError(404, "RESOURCE_NOT_FOUND", "资源不存在")`。角色来自服务端 Principal。运行 `python -m pytest tests/test_a01_contract.py` 可在 backend 虚拟环境核对样例、会话和错误结构。
