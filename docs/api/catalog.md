# 完整接口目录

由catalog.json生成。修改JSON后执行python scripts/render_team_plan.py。目录同时记录已有和规划操作，未完成项不表示当前可以调用。

除/internal/events外，路径均相对/api/v1。WS为WebSocket。建议补全项由对应负责人在第一轮契约确认。部分实现表示路径已有但完整规则或返回还需扩展。

共120项操作。每项仅一名后端负责人，页面调用方单列。

| 编号 | 操作 | 后端 | 调用方 | 交付任务 | 状态 | 来源 |
| --- | --- | --- | --- | --- | --- | --- |
| API-001 | `GET /health` | A | 全组 | [A01](../development/roadmap.md#a01) | 已有能力 | 骨架扩展 |
| API-002 | `POST /auth/login` | A | A、B、C、D | [A04](../development/roadmap.md#a04) | 已有能力 | 设计已有 |
| API-003 | `POST /auth/logout` | A | A、B、C、D | [A01](../development/roadmap.md#a01) | 已有能力 | 设计已有 |
| API-004 | `GET /me` | A | A、B、C、D | [A03](../development/roadmap.md#a03) | 已有能力 | 设计已有 |
| API-005 | `PATCH /me` | A | A | [A03](../development/roadmap.md#a03) | 已有能力 | 设计已有 |
| API-006 | `POST /auth/sms` | A | A | [A02](../development/roadmap.md#a02) | 已有能力 | 设计已有 |
| API-007 | `POST /auth/register` | A | A | [A02](../development/roadmap.md#a02) | 已有能力 | 设计已有 |
| API-008 | `POST /files` | A | A、C、B | [A03](../development/roadmap.md#a03) | 已有能力 | 设计已有 |
| API-009 | `GET /files/{id}` | A | A、C、B | [A03](../development/roadmap.md#a03) | 已有能力 | 建议补全 |
| API-010 | `POST /me/identity` | A | A、C | [A03](../development/roadmap.md#a03) | 已有能力 | 设计已有 |
| API-011 | `GET /me/contacts` | B | B | [B02](../development/roadmap.md#b02) | 已有能力 | 设计已有 |
| API-012 | `POST /me/contacts` | B | B | [B02](../development/roadmap.md#b02) | 已有能力 | 设计已有 |
| API-013 | `DELETE /me/contacts/{id}` | B | B | [B02](../development/roadmap.md#b02) | 已有能力 | 建议补全 |
| API-014 | `GET /drivers/me` | C | C | [C03](../development/roadmap.md#c03) | 已有能力 | 骨架扩展 |
| API-015 | `POST /drivers/me/materials` | C | C | [C03](../development/roadmap.md#c03) | 已有能力 | 设计已有 |
| API-016 | `GET /drivers/me/materials` | C | C | [C03](../development/roadmap.md#c03) | 已有能力 | 建议补全 |
| API-017 | `POST /drivers/me/online` | C | C | [C04](../development/roadmap.md#c04) | 已有能力 | 设计已有 |
| API-018 | `GET /drivers/me/hall` | C | C | [C04](../development/roadmap.md#c04) | 已有能力 | 设计已有 |
| API-019 | `POST /drivers/me/locations` | C | C | [C05](../development/roadmap.md#c05) | 已有能力 | 设计已有 |
| API-020 | `GET /drivers/me/income` | C | C | [C06](../development/roadmap.md#c06) | 已有能力 | 设计已有 |
| API-021 | `GET /drivers/me/reviews` | B | C | [B07](../development/roadmap.md#b07) | 已有能力 | 设计已有 |
| API-022 | `POST /quotes` | D | B | [D02](../development/roadmap.md#d02) | 已有能力 | 设计已有 |
| API-023 | `POST /orders` | D | B | [D03](../development/roadmap.md#d03) | 已有能力 | 设计已有 |
| API-024 | `GET /orders` | D | B、C | [D03](../development/roadmap.md#d03) | 已有能力 | 设计已有 |
| API-025 | `GET /orders/{id}` | D | B、C | [D03](../development/roadmap.md#d03) | 已有能力 | 设计已有 |
| API-026 | `POST /orders/{id}/cancel` | D | B、C | [D03](../development/roadmap.md#d03) | 已有能力 | 设计已有 |
| API-027 | `POST /orders/{id}/accept` | D | C | [D03](../development/roadmap.md#d03) | 已有能力 | 设计已有 |
| API-028 | `POST /offers/{id}/reject` | D | C | [D06](../development/roadmap.md#d06) | 已有能力 | 设计已有 |
| API-029 | `POST /orders/{id}/arrive` | D | C | [D04](../development/roadmap.md#d04) | 已有能力 | 设计已有 |
| API-030 | `POST /orders/{id}/start` | D | C | [D04](../development/roadmap.md#d04) | 已有能力 | 设计已有 |
| API-031 | `POST /orders/{id}/end` | D | C | [D04](../development/roadmap.md#d04) | 已有能力 | 设计已有 |
| API-032 | `POST /orders/{id}/payments` | D | B | [D05](../development/roadmap.md#d05) | 已有能力 | 设计已有 |
| API-033 | `GET /payments/{id}` | D | B、C | [D05](../development/roadmap.md#d05) | 已有能力 | 设计已有 |
| API-034 | `POST /payment-notifications/{provider}` | D | 外部服务 | [D05](../development/roadmap.md#d05) | 已有能力 | 设计已有 |
| API-035 | `POST /orders/{id}/reviews` | B | B | [B07](../development/roadmap.md#b07) | 已有能力 | 设计已有 |
| API-036 | `GET /orders/export` | B | B | [B08](../development/roadmap.md#b08) | 已有能力 | 设计已有 |
| API-037 | `POST /orders/{id}/shares` | B | B | [B08](../development/roadmap.md#b08) | 已有能力 | 设计已有 |
| API-038 | `DELETE /orders/{id}/shares/{share_id}` | B | B | [B08](../development/roadmap.md#b08) | 已有能力 | 建议补全 |
| API-039 | `GET /shares/{token}` | B | 分享访问者 | [B08](../development/roadmap.md#b08) | 已有能力 | 设计已有 |
| API-040 | `POST /tickets` | C | B、C | [C07](../development/roadmap.md#c07) | 已有能力 | 设计已有 |
| API-041 | `GET /tickets` | C | B、C | [C07](../development/roadmap.md#c07) | 已有能力 | 设计已有 |
| API-042 | `GET /admin/overview` | C | C | [C09](../development/roadmap.md#c09) | 已有能力 | 骨架扩展 |
| API-043 | `GET /admin/accounts` | C | C | [C03](../development/roadmap.md#c03) | 已有能力 | 建议补全 |
| API-044 | `GET /admin/accounts/{id}` | C | C | [C03](../development/roadmap.md#c03) | 已有能力 | 设计已有 |
| API-045 | `PATCH /admin/accounts/{id}` | C | C | [C03](../development/roadmap.md#c03) | 已有能力 | 设计已有 |
| API-046 | `GET /admin/qualifications` | C | C | [C03](../development/roadmap.md#c03) | 已有能力 | 设计已有 |
| API-047 | `POST /admin/qualifications` | C | C | [C03](../development/roadmap.md#c03) | 已有能力 | 设计已有 |
| API-048 | `GET /admin/vehicles` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 设计已有 |
| API-049 | `POST /admin/vehicles` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 设计已有 |
| API-050 | `PATCH /admin/vehicles/{id}` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-051 | `GET /admin/vehicle-types` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-052 | `POST /admin/vehicle-types` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-053 | `PATCH /admin/vehicle-types/{id}` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-054 | `GET /admin/orders` | C | C | [C09](../development/roadmap.md#c09) | 已有能力 | 设计已有 |
| API-055 | `POST /admin/tickets/{id}/resolve` | C | C | [C07](../development/roadmap.md#c07) | 已有能力 | 设计已有 |
| API-056 | `POST /admin/pricing-versions` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 设计已有 |
| API-057 | `GET /admin/pricing-versions` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-058 | `POST /admin/promotions` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 设计已有 |
| API-059 | `GET /admin/promotions` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-060 | `GET /admin/reports` | C | C | [C09](../development/roadmap.md#c09) | 已有能力 | 设计已有 |
| API-061 | `POST /admin/refunds` | D | C | [D08](../development/roadmap.md#d08) | 已有能力 | 设计已有 |
| API-062 | `POST /admin/algorithm-runs` | D | C | [D12](../development/roadmap.md#d12) | 已有能力 | 设计已有 |
| API-063 | `GET /admin/algorithm-runs` | D | C | [D12](../development/roadmap.md#d12) | 已有能力 | 设计已有 |
| API-064 | `GET /admin/algorithm-runs/{id}` | D | C | [D12](../development/roadmap.md#d12) | 已有能力 | 建议补全 |
| API-065 | `GET /vehicle-types` | C | B | [C02](../development/roadmap.md#c02) | 已有能力 | 建议补全 |
| API-066 | `GET /promotions` | C | B | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-MAP-CITIES | `GET /map/cities` | B | B | [B03](../development/roadmap.md#b03) | 已有能力 | 建议补全 |
| API-067 | `GET /map/search` | B | B、C | [B03](../development/roadmap.md#b03) | 已有能力 | 建议补全 |
| API-068 | `GET /map/reverse-geocode` | B | B、C | [B03](../development/roadmap.md#b03) | 已有能力 | 建议补全 |
| API-069 | `GET /map/reference-driving` | B | B、C | [B03](../development/roadmap.md#b03) | 已有能力 | 建议补全 |
| API-070 | `GET /demo/route` | D | B | [D02](../development/roadmap.md#d02) | 已有能力 | 骨架扩展 |
| API-071 | `WS /ws` | A | B、C | [A06](../development/roadmap.md#a06) | 已有能力 | 建议补全 |
| API-072 | `POST /internal/events` | A | D | [A06](../development/roadmap.md#a06) | 已有能力 | 设计已有 |
| API-073 | `GET /admin/tickets` | C | B、C | [C07](../development/roadmap.md#c07) | 已有能力 | 建议补全 |
| API-074 | `GET /tickets/{id}` | C | B、C | [C07](../development/roadmap.md#c07) | 已有能力 | 建议补全 |
| API-075 | `POST /tickets/{id}/events` | C | B、C | [C07](../development/roadmap.md#c07) | 已有能力 | 建议补全 |
| API-076 | `PATCH /me/contacts/{id}` | B | B | [B02](../development/roadmap.md#b02) | 已有能力 | 建议补全 |
| API-077 | `POST /me/phone/sms` | A | A | [A03](../development/roadmap.md#a03) | 已有能力 | 建议补全 |
| API-078 | `POST /admin/qualifications/{submission_id}/claim` | C | C | [C03](../development/roadmap.md#c03) | 已有能力 | 建议补全 |
| API-079 | `GET /map/static-map` | B | B、C | [B03](../development/roadmap.md#b03) | 已有能力 | 建议补全 |
| API-080 | `POST /admin/pricing-versions/trial` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-081 | `GET /orders/{id}/shares` | B | B | [B08](../development/roadmap.md#b08) | 已有能力 | 建议补全 |
| API-082 | `GET /admin/refunds/{id}` | D | C | [D08](../development/roadmap.md#d08) | 已有能力 | 建议补全 |
| API-CITY-01 | `GET /city/capabilities` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-02 | `GET /city/current` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-03 | `POST /city/join` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-04 | `GET /city/resolve` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-05 | `POST /city/scenarios` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-06 | `POST /city/scenarios/{id}/mode` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-07 | `POST /city/scenarios/{id}/orders` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-08 | `POST /city/scenarios/{id}/quotes` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-09 | `POST /city/scenarios/{id}/respond` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-10 | `POST /city/scenarios/{id}/tick` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-11 | `POST /city/scenarios/{id}/automatic` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-CITY-12 | `POST /city/scenarios/{id}/preference` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-LIVE-01 | `GET /me/active-order` | D | B、C | [D03](../development/roadmap.md#d03) | 已有能力 | 建议补全 |
| API-TRIP-DROPOFF | `GET /me/latest-dropoff` | D | B | [D04](../development/roadmap.md#d04) | 已有能力 | 建议补全 |
| API-LIVE-02 | `POST /quotes/driving` | D | B、C | [D02](../development/roadmap.md#d02) | 已有能力 | 建议补全 |
| API-LIVE-03 | `GET /drivers/me/dispatch-preference` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-LIVE-04 | `POST /drivers/me/dispatch-preference` | D | B、C | [D09](../development/roadmap.md#d09) | 已有能力 | 建议补全 |
| API-LIVE-05 | `GET /me/places` | B | B、C | [B02](../development/roadmap.md#b02) | 已有能力 | 建议补全 |
| API-LIVE-06 | `POST /me/places` | B | B、C | [B02](../development/roadmap.md#b02) | 已有能力 | 建议补全 |
| API-LIVE-07 | `DELETE /me/places/{id}` | B | B、C | [B02](../development/roadmap.md#b02) | 已有能力 | 建议补全 |
| API-LIVE-08 | `GET /orders/{id}/messages` | D | B、C | [D10](../development/roadmap.md#d10) | 已有能力 | 建议补全 |
| API-LIVE-09 | `POST /orders/{id}/messages` | D | B、C | [D10](../development/roadmap.md#d10) | 已有能力 | 建议补全 |
| API-LIVE-10 | `GET /orders/{id}/guidance` | D | B、C | [D04](../development/roadmap.md#d04) | 已有能力 | 建议补全 |
| API-LIVE-11 | `GET /map/coordinates` | B | B、C | [B03](../development/roadmap.md#b03) | 已有能力 | 建议补全 |
| API-LIVE-12 | `GET /admin/map/static-map` | C | C | [C09](../development/roadmap.md#c09) | 已有能力 | 建议补全 |
| API-DEMO-01 | `GET /city/scenarios/{id}/journeys/{order_id}` | D | B、C | [D04](../development/roadmap.md#d04) | 已有能力 | 建议补全 |
| API-DEMO-02 | `POST /city/scenarios/{id}/journey-step` | D | B、C | [D04](../development/roadmap.md#d04) | 已有能力 | 建议补全 |
| API-MODE-01 | `GET /drivers/me/workspace` | C | B、C | [C04](../development/roadmap.md#c04) | 已有能力 | 建议补全 |
| API-MODE-02 | `GET /map/nearby-vehicles` | C | B、C | [C04](../development/roadmap.md#c04) | 已有能力 | 建议补全 |
| API-MODE-03 | `POST /city/leave` | C | B、C | [C04](../development/roadmap.md#c04) | 已有能力 | 建议补全 |
| API-DEMO-03 | `GET /city/driver-orders/{order_id}/journey` | D | C | [D04](../development/roadmap.md#d04) | 已有能力 | 建议补全 |
| API-DEMO-04 | `POST /city/driver-orders/journey-step` | D | C | [D04](../development/roadmap.md#d04) | 已有能力 | 建议补全 |
| API-COUPON-01 | `GET /me/coupons` | C | B | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-COUPON-02 | `POST /me/coupons/daily` | C | B | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-COUPON-03 | `POST /admin/coupons` | C | C | [C08](../development/roadmap.md#c08) | 已有能力 | 建议补全 |
| API-TRIP-DEST | `POST /orders/{id}/destination` | D | B、C | [D04](../development/roadmap.md#d04) | 已有能力 | 建议补全 |
| API-TRIP-PREVIEW | `POST /orders/{id}/destination/preview` | D | B、C | [D04](../development/roadmap.md#d04) | 已有能力 | 建议补全 |

## 操作明细

### API-001 · 服务和数据库健康

- 操作为`GET /health`，后端负责人A，调用方全组。
- 权限要求为公开。
- 请求要点为无。
- 返回要点为status/demo。
- 主要异常为数据库不可用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A01](../development/roadmap.md#a01)，当前已有能力，来源为骨架扩展。

### API-002 · 登录

- 操作为`POST /auth/login`，后端负责人A，调用方A、B、C、D。
- 权限要求为公开。
- 请求要点为phone/password。
- 返回要点为access_token/expires_at/role。
- 主要异常为凭据错误/禁用；登录过频返回 429 LOGIN_RATE_LIMITED 和 retry_after_s。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A04](../development/roadmap.md#a04)，当前已有能力，来源为设计已有。

### API-003 · 退出

- 操作为`POST /auth/logout`，后端负责人A，调用方A、B、C、D。
- 权限要求为已登录。
- 请求要点为无。
- 返回要点为true。
- 主要异常为会话过期。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A01](../development/roadmap.md#a01)，当前已有能力，来源为设计已有。

### API-004 · 个人资料

- 操作为`GET /me`，后端负责人A，调用方A、B、C、D。
- 权限要求为已登录。
- 请求要点为无。
- 返回要点为脱敏Profile，id/role/display_name/phone/identity_status；管理员另含系统分配的 employee_no、department。
- 主要异常为会话失效。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A03](../development/roadmap.md#a03)，当前已有能力，来源为设计已有。

### API-005 · 修改个人资料

- 操作为`PATCH /me`，后端负责人A，调用方A。
- 权限要求为已登录本人。
- 请求要点为昵称 display_name、avatar_file_id 或 phone_change（新手机号、换绑挑战和验证码）；司机昵称与头像由实名资料决定，管理员工号和所属部门只读。
- 返回要点为Profile。
- 主要异常为非法字段、验证码错误/过期、号码已绑定、权限。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A03](../development/roadmap.md#a03)，当前已有能力，来源为设计已有。

### API-006 · 发送验证码

- 操作为`POST /auth/sms`，后端负责人A，调用方A。
- 权限要求为公开。
- 请求要点为phone/purpose/request标识。
- 返回要点为challenge_id/expires_in，测试配置可有测试提示。
- 主要异常为手机号已注册/频率/渠道不可用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A02](../development/roadmap.md#a02)，当前已有能力，来源为设计已有。

### API-007 · 注册

- 操作为`POST /auth/register`，后端负责人A，调用方A。
- 权限要求为公开。
- 请求要点为phone/challenge_id/code/password/role，仅PASSENGER或DRIVER。注册密码为6–16位，限定英文字母、数字及接口模式列出的半角标点。
- 返回要点为account_id。
- 主要异常为挑战过期/已消费/手机号重复。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A02](../development/roadmap.md#a02)，当前已有能力，来源为设计已有。

### API-008 · 私有材料上传

- 操作为`POST /files`，后端负责人A，调用方A、C、B。
- 权限要求为已登录按材料用途。
- 请求要点为multipart file、purpose：IDENTITY/PORTRAIT/AVATAR/DRIVING/VEHICLE/EVIDENCE；可解码 JPG/PNG ≤5 MiB；身份证件、驾驶证、行驶证也可上传未加密 PDF。
- 返回要点为file_id/mime_type/size_bytes。
- 主要异常为格式/体积/归属。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A03](../development/roadmap.md#a03)，当前已有能力，来源为设计已有。

### API-009 · 受控材料读取

- 操作为`GET /files/{id}`，后端负责人A，调用方A、C、B。
- 权限要求为本人或授权审核员。
- 请求要点为path id。
- 返回要点为图片或电子证件文件流。
- 主要异常为他人材料/不存在。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A03](../development/roadmap.md#a03)，当前已有能力，来源为建议补全。

### API-010 · 司乘提交实名材料

- 操作为`POST /me/identity`，后端负责人A，调用方A、C。
- 权限要求为乘客自愿、司机必需。
- 请求要点为证件类型、至少两个汉字的姓名、证件号码、正反面文件ID；司机另附本人照片、驾驶证和行驶证。
- 返回要点为submission_id/status=PENDING。
- 主要异常为材料无权/版本。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A03](../development/roadmap.md#a03)，当前已有能力，来源为设计已有。

### API-011 · 联系人列表

- 操作为`GET /me/contacts`，后端负责人B，调用方B。
- 权限要求为乘客本人。
- 请求要点为无。
- 返回要点为Contact[]。
- 主要异常为会话/权限。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B02](../development/roadmap.md#b02)，当前已有能力，来源为设计已有。

### API-012 · 新增联系人

- 操作为`POST /me/contacts`，后端负责人B，调用方B。
- 权限要求为乘客本人。
- 请求要点为name/phone（去首尾空白；相同姓名与手机号重试返回原记录）。
- 返回要点为Contact。
- 主要异常为会话/权限/字段无效。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B02](../development/roadmap.md#b02)，当前已有能力，来源为设计已有。

### API-013 · 删除联系人

- 操作为`DELETE /me/contacts/{id}`，后端负责人B，调用方B。
- 权限要求为乘客本人。
- 请求要点为path id。
- 返回要点为boolean。
- 主要异常为会话/权限/不存在（包括他人资源）。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B02](../development/roadmap.md#b02)，当前已有能力，来源为建议补全。

### API-014 · 司机档案

- 操作为`GET /drivers/me`，后端负责人C，调用方C。
- 权限要求为司机本人。
- 请求要点为无。
- 返回要点为DriverProfileDTO；含本人实际与体验平均分、有效pending_offer摘要、应答期限与订单版本。
- 主要异常为档案缺失。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C03](../development/roadmap.md#c03)，当前已有能力，来源为骨架扩展。

### API-015 · 司机提交资质车辆

- 操作为`POST /drivers/me/materials`，后端负责人C，调用方C。
- 权限要求为司机本人。
- 请求要点为file_id/type/vehicle、材料版本。
- 返回要点为提交版本与状态。
- 主要异常为文件无权/车牌/材料。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C03](../development/roadmap.md#c03)，当前已有能力，来源为设计已有。

### API-016 · 查询本人审核材料

- 操作为`GET /drivers/me/materials`，后端负责人C，调用方C。
- 权限要求为司机本人。
- 请求要点为版本/类型筛选。
- 返回要点为本人提交与审核结果。
- 主要异常为归属。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C03](../development/roadmap.md#c03)，当前已有能力，来源为建议补全。

### API-017 · 出收车

- 操作为`POST /drivers/me/online`，后端负责人C，调用方C。
- 权限要求为司机本人。
- 请求要点为online/vehicle_id。
- 返回要点为出车状态（OnlineStatusDTO）。
- 主要异常为未审核/车辆停用/占用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C04](../development/roadmap.md#c04)，当前已有能力，来源为设计已有。

### API-018 · 接单大厅

- 操作为`GET /drivers/me/hall`，后端负责人C，调用方C。
- 权限要求为合格出车司机；本机配对司机也可查看本人体验乘客待接单。
- 请求要点为服务端校验车型、订单范围和分页；常规订单仍需有效定位。
- 返回要点为可接Order摘要分页（HallOrderSummary，paired_experience 标识本机体验订单）。
- 主要异常为资格/位置过期。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C04](../development/roadmap.md#c04)，当前已有能力，来源为设计已有。

### API-019 · 上传位置

- 操作为`POST /drivers/me/locations`，后端负责人C，调用方C。
- 权限要求为司机本人且有效出车/履约。
- 请求要点为longitude/latitude/coord_system/collected_at/source。
- 返回要点为received_at/接收状态（LocationAcceptedDTO）。
- 主要异常为旧时间/无权/坐标系/异常观测。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C05](../development/roadmap.md#c05)，当前已有能力，来源为设计已有。

### API-020 · 司机收入

- 操作为`GET /drivers/me/income`，后端负责人C，调用方C。
- 权限要求为司机本人。
- 请求要点为from/to、分页；mode=REAL/SIMULATION/ALL，默认REAL。
- 返回要点为汇总（收入/冲正/净额/条数）与流水分页（DriverIncomeDTO）。
- 主要异常为区间/权限。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C06](../development/roadmap.md#c06)，当前已有能力，来源为设计已有。

### API-021 · 司机本人评价

- 操作为`GET /drivers/me/reviews`，后端负责人B，调用方C。
- 权限要求为司机本人。
- 请求要点为page、page_size（默认1/20，单页最多100）；mode=REAL/SIMULATION/ALL，默认REAL。
- 返回要点为本人评价分页（review_id、score、content、created_at），全量 average_score、rating_version、rating_updated_at。
- 主要异常为权限/司机档案不存在/分页参数。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B07](../development/roadmap.md#b07)，当前已有能力，来源为设计已有。

### API-022 · 正式路线费用报价

- 操作为`POST /quotes`，后端负责人D，调用方B。
- 权限要求为已登录乘客。
- 请求要点为QuoteRequest。
- 返回要点为QuoteDTO（含 simulated、historical_basis_version）。
- 主要异常为422无路/超区/节点/车型，409优惠版本、适用条件或额度不可用，503无路网/规则/历史速度。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D02](../development/roadmap.md#d02)，当前已有能力，来源为设计已有。

### API-023 · 创建即时或预约订单

- 操作为`POST /orders`，后端负责人D，调用方B。
- 权限要求为已登录乘客。
- 请求要点为quote_id/type=IMMEDIATE或RESERVATION；预约需appointment_at与报价时刻一致，30分钟后至7天内；可填 pickup_note（最多120字）。
- 返回要点为OrderDTO。
- 主要异常为报价过期变化/优惠名额或个人限次已用尽/冲突/预约时间。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D03](../development/roadmap.md#d03)，当前已有能力，来源为设计已有。

### API-024 · 本人订单列表

- 操作为`GET /orders`，后端负责人D，调用方B、C。
- 权限要求为乘客/司机本人。
- 请求要点为page/page_size/status/order_type/from/to；带时区，创建时间 [from,to)；mode=REAL/SIMULATION/ALL，默认REAL。
- 返回要点为分页 OrderSummary，按 id 倒序，先按本人归属过滤。乘客列表使用 mode=ALL，以 is_example 标注示例行程。
- 主要异常为非法分页/权限。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D03](../development/roadmap.md#d03)，当前已有能力，来源为设计已有。

### API-025 · 授权订单详情

- 操作为`GET /orders/{id}`，后端负责人D，调用方B、C。
- 权限要求为本人司乘或管理员。
- 请求要点为path id。
- 返回要点为OrderDTO，含已分配司机在本单模式下的平均分、报价来源/模拟标记、账单字段和 status_history；仅订单乘客在 ARRIVED 阶段可见 boarding_code，司乘可查看碰面说明。。
- 主要异常为归属/不存在。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D03](../development/roadmap.md#d03)，当前已有能力，来源为设计已有。

### API-026 · 取消

- 操作为`POST /orders/{id}/cancel`，后端负责人D，调用方B、C。
- 权限要求为本人乘客/授权管理员。
- 请求要点为reason/expected_version。
- 返回要点为OrderDTO。
- 主要异常为状态冲突/归属。
- 幂等键需要，expected_version需要。
- 交付任务[D03](../development/roadmap.md#d03)，当前已有能力，来源为设计已有。

### API-027 · 抢单或接受指派

- 操作为`POST /orders/{id}/accept`，后端负责人D，调用方C。
- 权限要求为合格司机。
- 请求要点为expected_version/offer_id；DISPATCHING 抢单，OFFERED 校验本人有效指派。
- 返回要点为OrderDTO。
- 主要异常为占用/资格/版本/指派无权。
- 幂等键需要，expected_version需要。
- 交付任务[D03](../development/roadmap.md#d03)，当前已有能力，来源为设计已有。

### API-028 · 拒绝指派

- 操作为`POST /offers/{id}/reject`，后端负责人D，调用方C。
- 权限要求为被指派司机。
- 请求要点为reason。
- 返回要点为OrderDTO；拒单/应答超时回待派，最终期限到则取消。
- 主要异常为已过期/归属。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D06](../development/roadmap.md#d06)，当前已有能力，来源为设计已有。

### API-029 · 到达上车点

- 操作为`POST /orders/{id}/arrive`，后端负责人D，调用方C。
- 权限要求为本人履约司机。
- 请求要点为expected_version。
- 返回要点为OrderDTO，ARRIVED 与服务端 arrived_at。
- 主要异常为状态/版本/观测异常。
- 幂等键需要，expected_version需要。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为设计已有。

### API-030 · 开始载客

- 操作为`POST /orders/{id}/start`，后端负责人D，调用方C。
- 权限要求为本人履约司机。
- 请求要点为StartOrderRequest：expected_version、司机向乘客核对的四位 boarding_code 和幂等键。
- 返回要点为OrderDTO，IN_TRIP/started_at 与更新后的 service_eta。
- 主要异常为状态/版本/观测异常。
- 幂等键需要，expected_version需要。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为设计已有。

### API-031 · 结束载客

- 操作为`POST /orders/{id}/end`，后端负责人D，调用方C。
- 权限要求为本人履约司机。
- 请求要点为expected_version，实测观测服务端获取。
- 返回要点为OrderDTO；FROZEN/WAIT_PAYMENT 或 REVIEW_REQUIRED/IN_TRIP（账单与释放占用均不生效）。
- 主要异常为状态/版本/观测异常。
- 幂等键需要，expected_version需要。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为设计已有。

### API-032 · 发起支付

- 操作为`POST /orders/{id}/payments`，后端负责人D，调用方B。
- 权限要求为本人乘客。
- 请求要点为channel=TEST；金额/应付单号取服务端冻结账单，Idempotency-Key 必填。
- 返回要点为201 PaymentDTO；同键原结果重放，在途支付复用原记录，零元 INTERNAL 确认。
- 主要异常为未冻结账单/幂等摘要冲突/金额不符/生产渠道未配置。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D05](../development/roadmap.md#d05)，当前已有能力，来源为设计已有。

### API-033 · 支付查询

- 操作为`GET /payments/{id}`，后端负责人D，调用方B、C。
- 权限要求为本订单乘客、履约司机或管理员。
- 请求要点为path id。
- 返回要点为PaymentDTO；未决记录按原渠道键核实恢复，不创建新扣款请求键。
- 主要异常为归属/渠道未知。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D05](../development/roadmap.md#d05)，当前已有能力，来源为设计已有。

### API-034 · 可信支付通知

- 操作为`POST /payment-notifications/{provider}`，后端负责人D，调用方外部服务。
- 权限要求为渠道来源验证，不用乘客Bearer。
- 请求要点为TEST 渠道原始正文（最多8192字节）和唯一 X-Test-Payment-Signature，调用 A05 校验。
- 返回要点为Result[bool] 确认回执；重复通知不重复入账。
- 主要异常为来源/金额/订单/交易号。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D05](../development/roadmap.md#d05)，当前已有能力，来源为设计已有。

### API-035 · 提交评价

- 操作为`POST /orders/{id}/reviews`，后端负责人B，调用方B。
- 权限要求为本人已完成订单乘客。
- 请求要点为score（1至5整数）、content（可选，最多1000字符）、Idempotency-Key。
- 返回要点为201 review_id，同键同内容返回原结果。
- 主要异常为未完成/已评价/归属/幂等冲突/评分或文本格式。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B07](../development/roadmap.md#b07)，当前已有能力，来源为设计已有。

### API-036 · 历史导出

- 操作为`GET /orders/export`，后端负责人B，调用方B。
- 权限要求为乘客本人。
- 请求要点为format=csv/pdf，按下单时间 from/to、status、order_type 筛选，最多1000条；mode=REAL/SIMULATION/ALL，默认REAL。
- 返回要点为UTF-8 BOM CSV 或中文 PDF 附件。
- 主要异常为超限 EXPORT_LIMIT_EXCEEDED/权限/无效区间或参数。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B08](../development/roadmap.md#b08)，当前已有能力，来源为设计已有。

### API-037 · 创建受限分享

- 操作为`POST /orders/{id}/shares`，后端负责人B，调用方B。
- 权限要求为本人乘客。
- 请求要点为本人订单id、Idempotency-Key。
- 返回要点为share_id、url（站内相对链接）、created_at、expires_at（24小时）。
- 主要异常为归属/幂等冲突/分享已失效。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B08](../development/roadmap.md#b08)，当前已有能力，来源为设计已有。

### API-038 · 撤销分享

- 操作为`DELETE /orders/{id}/shares/{share_id}`，后端负责人B，调用方B。
- 权限要求为本人乘客。
- 请求要点为订单id/share_id。
- 返回要点为撤销结果。
- 主要异常为归属。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B08](../development/roadmap.md#b08)，当前已有能力，来源为建议补全。

### API-039 · 访问脱敏分享

- 操作为`GET /shares/{token}`，后端负责人B，调用方分享访问者。
- 权限要求为有效分享令牌。
- 请求要点为path token。
- 返回要点为行程状态、类型、关键时间、失效时间与模拟标记。
- 主要异常为撤销/过期/不存在。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B08](../development/roadmap.md#b08)，当前已有能力，来源为设计已有。

### API-040 · 提交投诉、申诉及已支付订单退款申请

- 操作为`POST /tickets`，后端负责人C，调用方B、C。
- 权限要求为相关司乘。
- 请求要点为CreateTicketRequest，REFUND 仅限乘客本人已支付完成订单；LOST_ITEM 限本人已完成且有承运司机的行程。。
- 返回要点为TicketDTO（原始内容、证据与事件；TERMINATE 须行程已开始）。
- 主要异常为404 订单不可见；409 重复待处理退款申请；422 状态或参数错误。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C07](../development/roadmap.md#c07)，当前已有能力，来源为设计已有。

### API-041 · 查看本人工单

- 操作为`GET /tickets`，后端负责人C，调用方B、C。
- 权限要求为相关司乘。
- 请求要点为order_id/type/分页。
- 返回要点为工单分页；司机还可查看所承运行程的 LOST_ITEM 工单。。
- 主要异常为归属/查询范围。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C07](../development/roadmap.md#c07)，当前已有能力，来源为设计已有。

### API-042 · 基础运营概览

- 操作为`GET /admin/overview`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为无。
- 返回要点为passengers/drivers/online/orders。
- 主要异常为权限。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C09](../development/roadmap.md#c09)，当前已有能力，来源为骨架扩展。

### API-043 · 账户列表

- 操作为`GET /admin/accounts`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为关键字/角色/状态/分页。
- 返回要点为账户分页。
- 主要异常为非法筛选。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C03](../development/roadmap.md#c03)，当前已有能力，来源为建议补全。

### API-044 · 账户详情

- 操作为`GET /admin/accounts/{id}`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为id。
- 返回要点为脱敏账户及审核状态。
- 主要异常为权限/不存在。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C03](../development/roadmap.md#c03)，当前已有能力，来源为设计已有。

### API-045 · 账户启停

- 操作为`PATCH /admin/accounts/{id}`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为status/reason。
- 返回要点为账户状态/审计号。
- 主要异常为权限/并发。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C03](../development/roadmap.md#c03)，当前已有能力，来源为设计已有。

### API-046 · 待审核列表

- 操作为`GET /admin/qualifications`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为材料类型/状态/分页，按司乘实名、驾驶证和车辆材料区分。
- 返回要点为审核记录分页。
- 主要异常为筛选/权限。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C03](../development/roadmap.md#c03)，当前已有能力，来源为设计已有。

### API-047 · 审核材料版本

- 操作为`POST /admin/qualifications`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为submission_id/version_no/decision/opinion。
- 返回要点为审核版本与状态。
- 主要异常为旧版本/证据缺失。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C03](../development/roadmap.md#c03)，当前已有能力，来源为设计已有。

### API-048 · 车辆列表

- 操作为`GET /admin/vehicles`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为查询/分页。
- 返回要点为车辆分页。
- 主要异常为筛选。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为设计已有。

### API-049 · 登记车辆

- 操作为`POST /admin/vehicles`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为司机/车型/车牌/材料。
- 返回要点为车辆。
- 主要异常为车牌重复/无效材料。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为设计已有。

### API-050 · 更新启停车辆

- 操作为`PATCH /admin/vehicles/{id}`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为允许字段/状态/reason。
- 返回要点为车辆/审计。
- 主要异常为占用/资格/重复车牌。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-051 · 管理车型列表

- 操作为`GET /admin/vehicle-types`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为分页/状态。
- 返回要点为车型列表。
- 主要异常为权限/重复/关联。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-052 · 新增车型

- 操作为`POST /admin/vehicle-types`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为code/name。
- 返回要点为车型。
- 主要异常为权限/重复/关联。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-053 · 修改启停车型

- 操作为`PATCH /admin/vehicle-types/{id}`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为name/enabled/reason。
- 返回要点为车型/审计。
- 主要异常为权限/重复/关联。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-054 · 后台订单监控

- 操作为`GET /admin/orders`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为from/to（created_at 左闭右开）、status、order_type、order_no、order_id、abnormal、分页。
- 返回要点为订单监控分页（AdminOrderDTO：订单摘要、异常标记 open_tickets/billing_status、payment_id/payment_status、全流程 status_history）。
- 主要异常为区间非法/筛选值非法/权限。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C09](../development/roadmap.md#c09)，当前已有能力，来源为设计已有。

### API-055 · 工单处理

- 操作为`POST /admin/tickets/{id}/resolve`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为decision/reason/expected_status。
- 返回要点为TicketDTO；TERMINATE批准调用D08冻结实际账单并释放司机，观测异常保留工单待核查。
- 主要异常为非法处置/并发。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C07](../development/roadmap.md#c07)，当前已有能力，来源为设计已有。

### API-056 · 发布计价版本

- 操作为`POST /admin/pricing-versions`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为车型/起步/里程/时长费/有效区间。
- 返回要点为不可变规则版本。
- 主要异常为重叠/无效金额。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为设计已有。

### API-057 · 查询计价版本

- 操作为`GET /admin/pricing-versions`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为车型/有效期/分页。
- 返回要点为版本列表。
- 主要异常为筛选。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-058 · 发布优惠活动与版本

- 操作为`POST /admin/promotions`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为条件/额度/限次/有效期。
- 返回要点为活动及版本。
- 主要异常为额度/区间。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为设计已有。

### API-059 · 查询活动核销

- 操作为`GET /admin/promotions`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为状态/分页。
- 返回要点为活动/版本/额度。
- 主要异常为权限。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-060 · 运营报表

- 操作为`GET /admin/reports`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为from/to（必填，左闭右开，≤366 天）、vehicle_type_id。
- 返回要点为AdminReportDTO：订单/成功收款/司机结算汇总、按状态分布、按北京时间日序列、口径 definitions。
- 主要异常为区间无效/车型不存在/权限。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C09](../development/roadmap.md#c09)，当前已有能力，来源为设计已有。

### API-061 · 执行批准退款

- 操作为`POST /admin/refunds`，后端负责人D，调用方C。
- 权限要求为ADMIN且有效工单。
- 请求要点为RefundRequest：已批准有效工单ticket_id、成功payment_id、正金额amount、reason；同工单仅一个退款意图。
- 返回要点为RefundDTO；PENDING/UNKNOWN占用余额，CONFIRMED唯一收入冲正，失败保留历史。
- 主要异常为超额/未知/未批准。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D08](../development/roadmap.md#d08)，当前已有能力，来源为设计已有。

### API-062 · 创建实验

- 操作为`POST /admin/algorithm-runs`，后端负责人D，调用方C。
- 权限要求为ADMIN。
- 请求要点为CreateExperiment：type、已登记dataset_version、config（10至30个不同seeds、size≤200）；Idempotency-Key。
- 返回要点为202 ExperimentReceipt：run_id/status；持久化CREATED，由独立worker执行。
- 主要异常为未登记/未配置数据集、配置无效、同键不同内容冲突。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D12](../development/roadmap.md#d12)，当前已有能力，来源为设计已有。

### API-063 · 实验列表

- 操作为`GET /admin/algorithm-runs`，后端负责人D，调用方C。
- 权限要求为ADMIN。
- 请求要点为type/status/page/page_size≤100。
- 返回要点为Page[ExperimentSummary]：run_id、状态、数据版本、创建/开始/结束时间。
- 主要异常为筛选。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D12](../development/roadmap.md#d12)，当前已有能力，来源为设计已有。

### API-064 · 实验详情

- 操作为`GET /admin/algorithm-runs/{id}`，后端负责人D，调用方C。
- 权限要求为ADMIN。
- 请求要点为run_id；可选artifact（已登记jsonl文件名）、offset、limit≤500。
- 返回要点为ExperimentDetail：配置、指标、版本、产物摘要、失败代码及分页逐行结果；不暴露本地路径。
- 主要异常为不存在/权限/产物缺失或摘要不符。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D12](../development/roadmap.md#d12)，当前已有能力，来源为建议补全。

### API-065 · 可用车型目录

- 操作为`GET /vehicle-types`，后端负责人C，调用方B。
- 权限要求为已登录司乘。
- 请求要点为有效状态过滤。
- 返回要点为车型id/code/name/enabled（C01 VehicleTypeDTO）。
- 主要异常为服务不可用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C02](../development/roadmap.md#c02)，当前已有能力，来源为建议补全。

### API-066 · 本人可用优惠目录

- 操作为`GET /promotions`，后端负责人C，调用方B。
- 权限要求为乘客本人。
- 请求要点为车型/预计原价/出发时刻。
- 返回要点为可选优惠与条件，建单仍需D复核。
- 主要异常为条件无效。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-MAP-CITIES · 全国出发城市目录

- 操作为`GET /map/cities`，后端负责人B，调用方B。
- 权限要求为司乘。
- 请求要点为无。
- 返回要点为城市名称、所属省级行政区、行政区代码和 GCJ02 中心点。
- 主要异常为高德服务不可用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B03](../development/roadmap.md#b03)，当前已有能力，来源为建议补全。

### API-067 · 地图地点检索代理

- 操作为`GET /map/search`，后端负责人B，调用方B、C。
- 权限要求为司乘。
- 请求要点为keyword/region（优先区域，可留空全国搜索）。
- 返回要点为地点/坐标系/来源。
- 主要异常为高德中断/范围。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B03](../development/roadmap.md#b03)，当前已有能力，来源为建议补全。

### API-068 · 逆地址代理

- 操作为`GET /map/reverse-geocode`，后端负责人B，调用方B、C。
- 权限要求为司乘。
- 请求要点为longitude/latitude/coord_system（WGS84 或 GCJ02）。
- 返回要点为GCJ02 坐标、地址（可空）、来源。
- 主要异常为坐标无效/渠道。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B03](../development/roadmap.md#b03)，当前已有能力，来源为建议补全。

### API-069 · 参考驾车路线代理

- 操作为`GET /map/reference-driving`，后端负责人B，调用方B、C。
- 权限要求为司乘。
- 请求要点为origin_lng/origin_lat/destination_lng/destination_lat/coord_system=GCJ02。
- 返回要点为AMAP 参考折线、米、秒、更新时间（不计价）。
- 主要异常为渠道/坐标。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B03](../development/roadmap.md#b03)，当前已有能力，来源为建议补全。

### API-070 · 开发固定路线预览

- 操作为`GET /demo/route`，后端负责人D，调用方B。
- 权限要求为乘客且非生产。
- 请求要点为origin/destination预设点。
- 返回要点为固定distance/duration/fare/simulated。
- 主要异常为同点/非法地点。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D02](../development/roadmap.md#d02)，当前已有能力，来源为骨架扩展。

### API-071 · 订单授权订阅连接

- 操作为`WS /ws`，后端负责人A，调用方B、C。
- 权限要求为5秒内鉴权+订单归属。
- 请求要点为authenticate/subscribe_order。
- 返回要点为事件/重同步通知。
- 主要异常为未授权/失效/越权。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A06](../development/roadmap.md#a06)，当前已有能力，来源为建议补全。

### API-072 · 服务内部通知

- 操作为`POST /internal/events`，后端负责人A，调用方D。
- 权限要求为受控本机网络及服务凭据。
- 请求要点为event_key/order_id/数据库事件号。
- 返回要点为已读取Outbox的通知结果。
- 主要异常为来源无权/事件不存在。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A06](../development/roadmap.md#a06)，当前已有能力，来源为设计已有。

### API-073 · 管理工单列表

- 操作为`GET /admin/tickets`，后端负责人C，调用方B、C。
- 权限要求为ADMIN。
- 请求要点为类型/状态/订单/分页。
- 返回要点为工单分页。
- 主要异常为归属/证据无权/状态。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C07](../development/roadmap.md#c07)，当前已有能力，来源为建议补全。

### API-074 · 工单详情

- 操作为`GET /tickets/{id}`，后端负责人C，调用方B、C。
- 权限要求为相关司乘或ADMIN。
- 请求要点为工单id。
- 返回要点为事件、受控证据和处置结果。
- 主要异常为归属/证据无权/状态。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C07](../development/roadmap.md#c07)，当前已有能力，来源为建议补全。

### API-075 · 补充工单证据

- 操作为`POST /tickets/{id}/events`，后端负责人C，调用方B、C。
- 权限要求为相关司乘或ADMIN。
- 请求要点为event_type(EVIDENCE/COMMENT)/content/file_id。
- 返回要点为追加事件（TicketEventDTO）；管理员首次追加即受理。
- 主要异常为归属/证据无权/状态。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C07](../development/roadmap.md#c07)，当前已有能力，来源为建议补全。

### API-076 · 编辑联系人

- 操作为`PATCH /me/contacts/{id}`，后端负责人B，调用方B。
- 权限要求为乘客本人。
- 请求要点为path id、name/phone（完整表单）。
- 返回要点为Contact。
- 主要异常为会话/权限/字段无效/不存在/重复联系人冲突。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B02](../development/roadmap.md#b02)，当前已有能力，来源为建议补全。

### API-077 · 发送换绑手机验证码

- 操作为`POST /me/phone/sms`，后端负责人A，调用方A。
- 权限要求为已登录本人。
- 请求要点为新手机号 phone、request_id；固定用途 CHANGE_PHONE，绑定当前账户。
- 返回要点为challenge_id/expires_in，测试配置可有测试提示。
- 主要异常为手机号占用/格式/频率/渠道不可用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[A03](../development/roadmap.md#a03)，当前已有能力，来源为建议补全。

### API-078 · 受理待审材料

- 操作为`POST /admin/qualifications/{submission_id}/claim`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为无。
- 返回要点为受理后的审核记录（PENDING 视图隐去审核结论字段）。
- 主要异常为不存在/状态冲突/他人已受理。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C03](../development/roadmap.md#c03)，当前已有能力，来源为建议补全。

### API-079 · 高德选点底图代理

- 操作为`GET /map/static-map`，后端负责人B，调用方B、C。
- 权限要求为司乘。
- 请求要点为longitude/latitude/coord_system=GCJ02/zoom。
- 返回要点为640×400 PNG 或 JPEG 原图。
- 主要异常为渠道/坐标。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B03](../development/roadmap.md#b03)，当前已有能力，来源为建议补全。

### API-080 · 试算计价规则

- 操作为`POST /admin/pricing-versions/trial`，后端负责人C，调用方C。
- 权限要求为ADMIN。
- 请求要点为费率（起步/含里程/含时长/里程价/时长价）与样例里程、时长、优惠。
- 返回要点为费用明细（FareDTO，复用 FareService）。
- 主要异常为无效金额/参数。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-081 · 查看本人订单的有效分享

- 操作为`GET /orders/{id}/shares`，后端负责人B，调用方B。
- 权限要求为本人乘客。
- 请求要点为本人订单id、page（每页20条）。
- 返回要点为有效分享分页，仅含share_id、创建与失效时间。
- 主要异常为权限/归属/页码。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B08](../development/roadmap.md#b08)，当前已有能力，来源为建议补全。

### API-082 · 查询与恢复原退款结果

- 操作为`GET /admin/refunds/{id}`，后端负责人D，调用方C。
- 权限要求为ADMIN。
- 请求要点为退款ID。
- 返回要点为RefundDTO；按原渠道键查询核实，缺失时仅复用原键提交。
- 主要异常为不存在/渠道不一致/未决。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D08](../development/roadmap.md#d08)，当前已有能力，来源为建议补全。

### API-CITY-01 · Capabilities

- 操作为`GET /city/capabilities`，后端负责人D，调用方B、C。
- 权限要求为开发环境登录司乘，场景所有者或加入司机。
- 请求要点为city_schemas.py / order.schemas.py。
- 返回要点为CityState / QuoteDTO / OrderDTO。
- 主要异常为角色、归属、版本、占用或城市服务错误。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-02 · Current

- 操作为`GET /city/current`，后端负责人D，调用方B、C。
- 权限要求为开发环境登录司乘，场景所有者或加入司机。
- 请求要点为city_schemas.py / order.schemas.py。
- 返回要点为CityState / QuoteDTO / OrderDTO。
- 主要异常为角色、归属、版本、占用或城市服务错误。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-03 · Join

- 操作为`POST /city/join`，后端负责人D，调用方B、C。
- 权限要求为开发环境登录司乘，场景所有者或加入司机。
- 请求要点为city_schemas.py / order.schemas.py。
- 返回要点为CityState / QuoteDTO / OrderDTO。
- 主要异常为角色、归属、版本、占用或城市服务错误。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-04 · Resolve City

- 操作为`GET /city/resolve`，后端负责人D，调用方B、C。
- 权限要求为开发环境登录司乘，场景所有者或加入司机。
- 请求要点为city_schemas.py / order.schemas.py。
- 返回要点为CityState / QuoteDTO / OrderDTO。
- 主要异常为角色、归属、版本、占用或城市服务错误。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-05 · Create

- 操作为`POST /city/scenarios`，后端负责人D，调用方B、C。
- 权限要求为开发环境登录司乘，场景所有者或加入司机。
- 请求要点为city_schemas.py / order.schemas.py。
- 返回要点为CityState / QuoteDTO / OrderDTO。
- 主要异常为角色、归属、版本、占用或城市服务错误。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-06 · Mode

- 操作为`POST /city/scenarios/{id}/mode`，后端负责人D，调用方B、C。
- 权限要求为开发环境登录司乘，场景所有者或加入司机。
- 请求要点为city_schemas.py / order.schemas.py。
- 返回要点为CityState / QuoteDTO / OrderDTO。
- 主要异常为角色、归属、版本、占用或城市服务错误。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-07 · Book

- 操作为`POST /city/scenarios/{id}/orders`，后端负责人D，调用方B、C。
- 权限要求为开发环境登录司乘，场景所有者或加入司机。
- 请求要点为city_schemas.py / order.schemas.py。
- 返回要点为CityState / QuoteDTO / OrderDTO。
- 主要异常为角色、归属、版本、占用或城市服务错误。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-08 · 城市真实地址路线与优惠报价

- 操作为`POST /city/scenarios/{id}/quotes`，后端负责人D，调用方B、C。
- 权限要求为开发环境登录司乘，场景所有者或加入司机。
- 请求要点为QuoteRequest；起终点 GCJ02 地址；配置高德时使用供应商驾车里程与时长。选择示例路线时传 preset_route=true，按场景教学路网计价。
- 返回要点为QuoteDTO；路线 source=AMAP 与 ETA method=AMAP，或明确标记的自主模拟结果。
- 主要异常为403/404 角色归属；422 城市范围/路线不可达；503 高德或计价不可用，不伪造回退报价。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-09 · Respond

- 操作为`POST /city/scenarios/{id}/respond`，后端负责人D，调用方B、C。
- 权限要求为开发环境登录司乘，场景所有者或加入司机。
- 请求要点为city_schemas.py / order.schemas.py。
- 返回要点为CityState / QuoteDTO / OrderDTO。
- 主要异常为角色、归属、版本、占用或城市服务错误。
- 幂等键需要，expected_version需要。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-10 · Tick

- 操作为`POST /city/scenarios/{id}/tick`，后端负责人D，调用方B、C。
- 权限要求为开发环境登录司乘，场景所有者或加入司机。
- 请求要点为city_schemas.py / order.schemas.py。
- 返回要点为CityState / QuoteDTO / OrderDTO。
- 主要异常为角色、归属、版本、占用或城市服务错误。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-11 · 切换模拟司机自动应答

- 操作为`POST /city/scenarios/{id}/automatic`，后端负责人D，调用方B、C。
- 权限要求为开发环境场景所有者（automatic）或已加入的司机本人（preference）。
- 请求要点为CityAutomatic / CityMode。
- 返回要点为CityState。
- 主要异常为401/403/404/409/422。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-CITY-12 · 司机本人切换平台派单与抢单偏好

- 操作为`POST /city/scenarios/{id}/preference`，后端负责人D，调用方B、C。
- 权限要求为开发环境场景所有者（automatic）或已加入的司机本人（preference）。
- 请求要点为CityAutomatic / CityMode。
- 返回要点为CityState。
- 主要异常为401/403/404/409/422。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-LIVE-01 · 恢复本人未完成行程

- 操作为`GET /me/active-order`，后端负责人D，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为experience_router.py / order.schemas.py / map_router.py；mode=REAL/SIMULATION/ALL，默认REAL。
- 返回要点为OrderDTO | null。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D03](../development/roadmap.md#d03)，当前已有能力，来源为建议补全。

### API-TRIP-DROPOFF · 获取本次登录后最后一次下车的位置

- 操作为`GET /me/latest-dropoff`，后端负责人D，调用方B。
- 权限要求为仅本人乘客会话。
- 请求要点为无。
- 返回要点为PassengerDropoff | null。
- 主要异常为401/403。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为建议补全。

### API-LIVE-02 · 高德道路报价（本机配对账号使用独立体验车队）

- 操作为`POST /quotes/driving`，后端负责人D，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为experience_router.py / order.schemas.py / map_router.py。
- 返回要点为QuoteDTO。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D02](../development/roadmap.md#d02)，当前已有能力，来源为建议补全。

### API-LIVE-03 · 读取常规司机接单偏好

- 操作为`GET /drivers/me/dispatch-preference`，后端负责人D，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为experience_router.py / order.schemas.py / map_router.py。
- 返回要点为DispatchPreference。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-LIVE-04 · 切换常规司机接单偏好

- 操作为`POST /drivers/me/dispatch-preference`，后端负责人D，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为experience_router.py / order.schemas.py / map_router.py。
- 返回要点为DispatchPreference。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D09](../development/roadmap.md#d09)，当前已有能力，来源为建议补全。

### API-LIVE-05 · 本人常用地址

- 操作为`GET /me/places`，后端负责人B，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为experience_router.py / order.schemas.py / map_router.py。
- 返回要点为SavedPlaceDTO[]。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B02](../development/roadmap.md#b02)，当前已有能力，来源为建议补全。

### API-LIVE-06 · 按标签保存常用地址

- 操作为`POST /me/places`，后端负责人B，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为experience_router.py / order.schemas.py / map_router.py。
- 返回要点为SavedPlaceDTO。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B02](../development/roadmap.md#b02)，当前已有能力，来源为建议补全。

### API-LIVE-07 · 删除本人常用地址

- 操作为`DELETE /me/places/{id}`，后端负责人B，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为experience_router.py / order.schemas.py / map_router.py。
- 返回要点为bool。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B02](../development/roadmap.md#b02)，当前已有能力，来源为建议补全。

### API-LIVE-08 · 读取本人订单司乘消息

- 操作为`GET /orders/{id}/messages`，后端负责人D，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为experience_router.py / order.schemas.py / map_router.py。
- 返回要点为MessageDTO[]。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D10](../development/roadmap.md#d10)，当前已有能力，来源为建议补全。

### API-LIVE-09 · 幂等发送司乘消息

- 操作为`POST /orders/{id}/messages`，后端负责人D，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为experience_router.py / order.schemas.py / map_router.py。
- 返回要点为MessageDTO。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D10](../development/roadmap.md#d10)，当前已有能力，来源为建议补全。

### API-LIVE-10 · 实时接驾和剩余道路路线

- 操作为`GET /orders/{id}/guidance`，后端负责人D，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为订单 ID；可选 scenario_id 用于已加入该场景的履约司机。
- 返回要点为LiveGuidance。eta 表示当前路段的预计到达时间，delivery_eta 表示预计送达时间。接驾时计入两段道路耗时，等待上车时按立即出发估算。定位过期时清空对应估时。模拟运行按车速及剩余里程估算，可用时结合高德路况修正（JOURNEY_TRAFFIC），否则标记 JOURNEY_SPEED。travelled_paths 按定位缺口分段返回已驶轨迹。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为建议补全。

### API-LIVE-11 · 设备坐标转GCJ02

- 操作为`GET /map/coordinates`，后端负责人B，调用方B、C。
- 权限要求为登录且角色与对象归属校验；详见OpenAPI和live-trip-experience.md。
- 请求要点为experience_router.py / order.schemas.py / map_router.py。
- 返回要点为MapPoint。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[B03](../development/roadmap.md#b03)，当前已有能力，来源为建议补全。

### API-LIVE-12 · 后台行程监控底图

- 操作为`GET /admin/map/static-map`，后端负责人C，调用方C。
- 权限要求为仅管理员。
- 请求要点为longitude/latitude/zoom/width/height/coord_system。
- 返回要点为PNG/JPEG。
- 主要异常为401/403/422/503。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C09](../development/roadmap.md#c09)，当前已有能力，来源为建议补全。

### API-DEMO-01 · 场景成员读取模拟行程进度

- 操作为`GET /city/scenarios/{id}/journeys/{order_id}`，后端负责人D，调用方B、C。
- 权限要求为仅开发测试环境、场景所有者或已加入司机。
- 请求要点为JourneyStep / order_id。
- 返回要点为JourneyDTO。
- 主要异常为401/403/404/409/422/503。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为建议补全。

### API-DEMO-02 · 场景履约司机分步推进模拟接驾与载客

- 操作为`POST /city/scenarios/{id}/journey-step`，后端负责人D，调用方B、C。
- 权限要求为仅开发测试环境、已加入场景的履约司机；旧版虚拟司机订单由场景司机恢复；乘客禁止推进。
- 请求要点为JourneyStep / order_id。
- 返回要点为JourneyDTO。
- 主要异常为401/403/404/409/422/503。
- 幂等键需要，expected_version需要。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为建议补全。

### API-MODE-01 · 司机实际业务状态、场景归属及当前订单

- 操作为`GET /drivers/me/workspace`，后端负责人C，调用方B、C。
- 权限要求为仅司机本人。
- 请求要点为无。
- 返回要点为DriverWorkspace；已配置的体验司机可获得本人体验车队入口。
- 主要异常为401/403/409/422。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C04](../development/roadmap.md#c04)，当前已有能力，来源为建议补全。

### API-MODE-02 · 附近车辆；本机配对账号返回匿名道路车流和转弯轨迹，其余仅返回真实空闲车辆

- 操作为`GET /map/nearby-vehicles`，后端负责人C，调用方B、C。
- 权限要求为仅乘客。
- 请求要点为longitude/latitude。
- 返回要点为NearbyFleet。
- 主要异常为401/403/409/422。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C04](../development/roadmap.md#c04)，当前已有能力，来源为建议补全。

### API-MODE-03 · 司机退出模拟场景并清除位置、收车

- 操作为`POST /city/leave`，后端负责人C，调用方B、C。
- 权限要求为已加入场景的司机；存在占用则拒绝。
- 请求要点为无。
- 返回要点为left。
- 主要异常为401/403/409/422。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C04](../development/roadmap.md#c04)，当前已有能力，来源为建议补全。

### API-DEMO-03 · 读取本人已接订单的模拟运行进度

- 操作为`GET /city/driver-orders/{order_id}/journey`，后端负责人D，调用方C。
- 权限要求为开发或测试环境，仅该订单的履约司机。
- 请求要点为路径参数 order_id。
- 返回要点为JourneyDTO，travelled_path 表示当前阶段已驶过的路线。
- 主要异常为401/403/404/409/422/503。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为建议补全。

### API-DEMO-04 · 切换或推进本人已接订单的模拟运行

- 操作为`POST /city/driver-orders/journey-step`，后端负责人D，调用方C。
- 权限要求为开发或测试环境，仅该订单的履约司机。
- 请求要点为JourneyStep、订单版本、演示进度版本及幂等键。PREPARE 只允许履约司机在接单后、确认到达前执行，后续步骤沿用同一订单。
- 返回要点为JourneyDTO，travelled_path 表示当前阶段已驶过的路线。
- 主要异常为401/403/404/409/422/503。
- 幂等键需要，expected_version需要。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为建议补全。

### API-COUPON-01 · 查询每日领券及本人可用券

- 操作为`GET /me/coupons`，后端负责人C，调用方B。
- 权限要求为仅乘客本人。
- 请求要点为无。
- 返回要点为CouponCenter，含随机候选、北京时间今日领取状态、可用个人券。
- 主要异常为401/403；发放目标不存在 404、幂等冲突 409、参数非法 422。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-COUPON-02 · 每日随机领券

- 操作为`POST /me/coupons/daily`，后端负责人C，调用方B。
- 权限要求为仅乘客本人。
- 请求要点为无；同一乘客同一北京时间自然日返回原券。
- 返回要点为WalletCoupon，领取后72小时内有效。
- 主要异常为401/403；发放目标不存在 404、幂等冲突 409、参数非法 422。
- 幂等键按业务契约；只读不需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-COUPON-03 · 定向发放出行券

- 操作为`POST /admin/coupons`，后端负责人C，调用方C。
- 权限要求为仅管理员。
- 请求要点为AdminCouponRequest、UUID 幂等键。
- 返回要点为WalletCoupon，写入指定乘客券包并留存审计。
- 主要异常为401/403；发放目标不存在 404、幂等冲突 409、参数非法 422。
- 幂等键需要，expected_version未统一要求，审核版本等以该操作契约为准。
- 交付任务[C08](../development/roadmap.md#c08)，当前已有能力，来源为建议补全。

### API-TRIP-DEST · 行驶中修改目的地

- 操作为`POST /orders/{id}/destination`，后端负责人D，调用方B、C。
- 权限要求为乘客且为订单本人，状态为 IN_TRIP。
- 请求要点为ChangeDestination，包含 expected_version 与 destination。
- 返回要点为OrderDTO。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键需要，expected_version需要。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为建议补全。

### API-TRIP-PREVIEW · 改道前预览车费与到达时间

- 操作为`POST /orders/{id}/destination/preview`，后端负责人D，调用方B、C。
- 权限要求为乘客且为订单本人，状态为 IN_TRIP。
- 请求要点为ChangeDestination，包含 expected_version 与 destination。
- 返回要点为DestinationPreview，两种路线的预计总价与到达时刻。只读，不改订单、账单或优惠占用。。
- 主要异常为401/403/404/409/422/429/503，按接口适用。
- 幂等键按业务契约；只读不需要，expected_version需要。
- 交付任务[D04](../development/roadmap.md#d04)，当前已有能力，来源为建议补全。
