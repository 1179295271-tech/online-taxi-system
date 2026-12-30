# A01 认证、短信与私有文件联调契约

A01 对应 FR-01 至 FR-03。已接通的登录、退出、当前账户与健康检查使用 `/api/v1` 前缀。短信和文件的 HTTP 实现分别在 A02、A03 交付。本阶段用 [JSON 样例](../../backend/tests/fixtures/a01.json) 和 [Python 协议](../../backend/app/modules/auth/contracts.py) 替代未接通的提供方。

## 当前身份与会话

| 调用方 | 接入点 | 可验证的行为 |
| --- | --- | --- |
| B 乘客页面与服务 | HTTP 发送 Bearer 凭据。后端路由使用 `Depends(require(Role.PASSENGER))` | 本人 ID 取自认证结果。司机访问乘客联系人返回 403。 |
| C 司机与后台 | 司机使用 `require(Role.DRIVER)`，后台使用 `require(Role.ADMIN)` | 角色检查后另行核实司机归属或具体审核授权。 |
| D 订单与调度 | 注入 `User` 与 `DB`，在业务命令中调用 `IdentityService.current_user(db, principal)` | 得到字符串 account_id、role、identity_status，并在当前事务中复核会话及账户。外层命令负责提交。 |

`current` 从 Bearer 凭据解析账户和会话，`require` 检查允许的角色。`IdentityService.require_active` 返回经复核的 Principal。乘客未提交材料时 identity_status 返回 NOT_REQUIRED，自愿提交后返回实际审核状态，叫车与预约只校验有效乘客会话。司机业务要求实名时，`require_identity` 检查 APPROVED，其他状态返回 403 / IDENTITY_REQUIRED。该方法由具体用例选择调用。各角色登录与读取本人资料的测试可直接复用 [现有用例](../../backend/tests/test_framework.py)。

成功 JSON 包含 data 和 trace_id。失败 JSON 包含 error.code、message、details、trace_id，响应头 X-Trace-Id 与正文一致。输入错误的 details 为字段位置列表，例如 `[["body","phone"]]`。无额外信息时为 null。凭据错误返回 401 / INVALID_CREDENTIALS。格式合法的手机号未注册时，登录页显示“该手机号未注册”。凭据缺失、过期或已退出返回 401 / SESSION_EXPIRED，账户停用或会话版本失效返回 401 / SESSION_REVOKED，角色不符返回 403 / FORBIDDEN。数据库不可用时健康检查返回 503 / DATABASE_UNAVAILABLE。

## 短信与文件的测试替身

- **A02 注册短信**。使用 sms_request 和 sms_success 构造申请与响应。SmsPort.send 接收申请与服务端生成的验证码，渠道不可用时抛出 503 / PROVIDER_UNAVAILABLE。业务服务限制同一手机号和用途至少间隔 60 秒，频繁请求使用 sms_limited。验证码有效期 300 秒，VerificationService.consume 按手机号、用途、挑战及验证码校验，消费与创建账户使用同一事务。
- **C03 / C07 材料审核**。上传使用 multipart 文件，服务端检查可解码的 JPG 或 PNG（证件也支持 PDF），最大 5 MiB，返回 file_uploaded 中的元数据。材料提交先用 get_owned 验证本人归属及用途。读取时用 open_authorized 校验本人或审核员与所办事项的授权关系，返回带正确 MIME 的二进制流。未获得读取权限与文件缺失使用同一 file_unavailable 响应。
- **测试方法**。在调用方测试中向待测服务注入实现相应 Protocol 的替身。读取成功可用 `contextlib.closing(io.BytesIO(image_bytes))` 返回已知测试图像。越权或缺失用 `BusinessError(404, "RESOURCE_NOT_FOUND", "资源不存在")`。角色来自服务端 Principal。运行 `python -m pytest tests/test_a01_contract.py` 可在 backend 虚拟环境核对样例、会话和错误结构。

## A03 本人资料与材料交接

- 管理员的工号和所属部门由系统维护，个人资料页只读展示这两项。GET /me 返回工号 employee_no 与所属部门 department。初始工号为 ADM- 加至少六位账户编号，初始部门为平台运营部。服务器可在 backend 目录运行 `python -m app.manage_staff <账户ID> --department "部门名称" [--employee-no 工号]` 更新分配。
- 乘客和管理员可通过 PATCH /me 保存昵称 display_name 或本人 AVATAR 文件 avatar_file_id。换号先 POST /me/phone/sms 申请新手机号验证码，再 PATCH /me 提交 phone_change（phone、challenge_id、code）。手机号须为 1 开头的 11 位数字，验证码与当前账户、用途和新号码绑定；验证码消费与唯一号码更新在同一事务完成。下次使用新号码和原密码登录。个人资料保留脱敏手机号，头像为空时显示默认图。司机昵称取实名姓名，头像取单独上传的 PORTRAIT 本人照片。
- POST /files 接受 JPG/PNG（每张 ≤5 MiB；IDENTITY、DRIVING、VEHICLE 同时接受未加密且可读取的 PDF）。证件两面分别使用 IDENTITY，司机本人照使用 PORTRAIT；原有资质及工单用途继续使用 DRIVING、VEHICLE、EVIDENCE。文件必须归属当前登录人。
- POST /me/identity 接收 document_type、real_name、document_number、file_id（正面）、back_file_id（反面），姓名须为 2 至 64 个汉字，司机另须 portrait_file_id、driving_file_id 和 vehicle_file_id。类型为 RESIDENT_ID、HK_MACAO_PERMIT、TAIWAN_PERMIT、PASSPORT、OTHER。身份证号按18位基本格式校验，真实性由审核员比对材料。乘客自愿提交，任何审核状态均可使用乘客服务。司机须审核通过才能出车。
- 每个审核版本通过 identity_document 关联正反面、姓名、证件类型、加密号码及本人照。完整号码不进入资料响应。生产配置 IDENTITY_DOCUMENT_KEY（Fernet 密钥），开发环境自动在 PRIVATE_FILE_ROOT 保存 .identity.key，备份时应保留对应密钥。审核服务可在完成授权后解密比对。旧单图申请或缺少驾驶证、行驶证的旧司机申请可通过资料页补充为新版本，原记录仍保留。
- C03 在审核事务中按账户、最新 IDENTITY 版本复核待审状态，写入 qualification_submission 的 status、reviewer_id、reviewed_at、opinion，同步 user_account.identity_status。资料页及身份服务优先读取最新版本。实名审核通过后出车仍需校验驾驶证及车辆。
- C03/C07 可复用 app.modules.auth.files 的 get_owned 和 open_authorized；本人、材料记录关联的审核管理员或证据所属工单的处理管理员可读取相应文件。未关联事项的管理员不能任意调阅。C03 受理待审件时可用 reviewer_id 记录具体经办人，待审对外 DTO 仍按 C01 隐去审核结论字段，完成审核后再返回审核人和时间。管理端受理与审核操作由 C03/C07 实现。

## A04 登录限流、会话与真实短信验收

- 同一手机号在滚动 120 秒内连续登录失败 5 次时，前 5 次照常返回 401。下次尝试若这 5 次仍在窗口内，返回 429 并从此时起锁定 60 秒，正确密码也须等待。锁定期间重试不延长时间；成功登录清零，锁定到期后重新计数。未注册、密码错误、停用账户的登录失败均计入。来源另外保留每 60 秒最多 120 次请求的保护。429 包含 LOGIN_RATE_LIMITED、整数 retry_after_s、scope（phone 或 source）及同值 Retry-After 响应头。登录页按服务器剩余秒数倒计时。所有 API 进程共享数据库记录；代理部署只信任实际反向代理转发的地址。
- A03、C03 的路由保持原路径。退出仅撤销当前会话。管理员启停账户时，C03 调用 `IdentityService.change_account_status`，在审计事务中更新会话版本；并发版本变化返回 409。停用后所有设备的旧令牌失效，恢复启用后须重新登录。过期、退出返回 401 `SESSION_EXPIRED`，账户停用或版本变更返回 401 `SESSION_REVOKED`。
- 私有材料读取和关联入口重新检查会话、文件用途或授权经办关系。他人文件与不存在的文件统一返回 404。业务日志按路由模板记录状态及追踪号。短信请求、云片回复正文、验证码、口令、令牌和证件内容不写入业务日志。
- 安装新版本先在 backend 虚拟环境运行 `python -m alembic upgrade head`。新增 `login_window` 保存限流范围摘要、次数及截止时间，新迁移父版本为 `b4d1f932ec07`。
- 开发与测试默认使用 `SMS_PROVIDER=test`。生产配置为 `SMS_PROVIDER=yunpian`，在后端私有环境中提供 `YUNPIAN_API_KEY`，并分别填写 `SMS_REGISTER_TEMPLATE`、`SMS_CHANGE_PHONE_TEMPLATE`。模板应匹配该账户签名和已审核的正文，在验证码位置填写一个 `{code}`。连接超时可通过 `SMS_TIMEOUT_SECONDS` 配置，默认 5 秒。渠道受理后服务端才允许校验该挑战，真实渠道响应不含测试码。网络超时或受理失败保留原发送间隔，待确认挑战不可消费；不自动重发。协议依据见[云片国内单条发送接口](https://www.yunpian.com/official/document/sms/zh_cn/domestic_single_send)。
- 本地验收使用测试模式和模拟 HTTPS 传输，覆盖注册、换号、有效受理、超时、错误响应及生产环境隔离。复验命令为 `python -m pytest -q tests/test_a04_auth.py tests/test_a02_registration.py tests/test_a03_profile.py tests/test_c03_qualification.py`。真实短信到机尚未验证，是否以测试模式完成课程验收待教师确认。
