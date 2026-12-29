h('3.5  系统接口设计',page=True)
h('3.5.1  统一接口规范',3)
design('DS-API','接口、数据类型和错误约定','IF-01—05、NFR-17、23—24',
'业务接口前缀为/api/v1，使用UTF-8和JSON。传入时刻使用带时区的ISO 8601，响应金额为十进制字符串，ID在前端按字符串处理以避免JavaScript大整数精度损失。所有受保护请求执行账户状态、角色和对象归属检查。')
table('接口统一约定',['项目','约定'],[
['认证','Authorization Bearer访问凭据。登录签发会话，退出撤销，禁用账户立即失效。'],
['写入幂等','建单、接单、取消、结束、支付等请求携带Idempotency-Key。同键同内容重放结果，同键异内容返回409。'],
['状态版本','更新命令携带expected_version。状态变化或版本冲突返回当前状态，客户端刷新。'],
['分页','page从1开始，page_size默认20、最大100。返回items、page、page_size、total。'],
['成功响应','data为结果，trace_id为追踪号。创建返回201，普通读取/命令成功返回200。'],
['异常响应','error含稳定code、可读message、必要details和trace_id，不返回堆栈及秘密。'],
['输入限制','坐标合法、枚举合法、非负金额、有效时间。上传只允许可解码JPG/PNG且≤5MB。'],
['时间区间','查询使用[start,end)半开区间，界面按Asia/Shanghai展示，库内按UTC比较。'],
['超时与重试','外部连接初值3秒、单次总超时10秒。只对可安全重试操作至多重试1次，复用幂等键。']],[2.5,10.9])
table('HTTP和业务错误码',['HTTP','业务码','处理'],[
['400/422','INVALID_ARGUMENT / INVALID_COORDINATE','提示字段及约束，保留可恢复输入'],
['401','SESSION_EXPIRED / SESSION_REVOKED','重新登录，不自动重放付款'],
['403','FORBIDDEN / OWNER_MISMATCH','拒绝读取或修改他人对象'],
['404','RESOURCE_NOT_FOUND','不暴露无权访问对象的内容'],
['409','STATE_CONFLICT / DRIVER_BUSY / IDEMPOTENCY_CONFLICT','显示最新状态或重新确认'],
['409','QUOTE_CHANGED / PROMOTION_UNAVAILABLE','返回新报价，要求确认后再提交'],
['429','SMS_RATE_LIMITED','返回retry_after秒数'],
['503','PROVIDER_UNAVAILABLE / ROUTE_UNAVAILABLE / ETA_UNAVAILABLE','显示来源与受限功能，不创建虚假成功']],[1.3,6.1,6.0])

h('3.5.2  内部业务接口',3)
p('下表省略共同前缀/api/v1。身份来自服务端会话，乘客和司机ID不得由前端自由指定。涉及实验、规则和审核的入口仅管理员可调用。表中列出关键字段，完整模式由Pydantic生成OpenAPI并以契约测试核对。')
APIS=[
('公共账户',[
('POST /auth/sms','公开，phone、purpose','challenge_id、expires_in','频率限制'),
('POST /auth/register','公开，phone、code、password、role','account_id','验证码/重复手机号'),
('POST /auth/login','公开，phone、password','access_token、expires_at、role','凭据错误'),
('POST /auth/logout','登录账户','已撤销会话','会话失效'),
('GET/PATCH /me','登录账户，个人资料','脱敏账户','非法字段'),
('POST /me/identity','乘客，file_id','submission_id、status','材料无权'),
('GET/POST/DELETE /me/contacts','乘客，联系人或id','本人联系人','归属错误'),
('POST/GET /files','授权上传/读取，file_id','私有文件编号或受控流','格式/超限')]),
('乘客与订单',[
('POST /quotes','乘客，见报价请求','quote_id、路线及明细','无路/无法预测'),
('POST /orders','乘客，quote_id、type、appointment_at','订单及version','报价变化/冲突'),
('GET /orders','司乘，时间、状态、分页','本人历史items','非法筛选'),
('GET /orders/{id}','相关司乘或管理员','OrderDTO、账单与日志摘要','对象无权'),
('POST /orders/{id}/cancel','乘客/管理员，reason、expected_version','最新OrderDTO','状态冲突'),
('POST /orders/{id}/reviews','乘客，score、content','review_id','未支付/已评价'),
('GET /orders/export','乘客，filter、CSV或PDF','文件、条数、生成时间','超1000条'),
('POST/DELETE /orders/{id}/shares','乘客，share_id用于撤销','受限链接或撤销结果','非本人订单'),
('GET /shares/{token}','持有效分享链接','脱敏位置与进度','到期/撤销')]),
('司机履约',[
('POST /drivers/me/materials','司机，file_id、type、vehicle','审核版本','材料无效'),
('POST /drivers/me/online','司机，online、vehicle_id','出车状态','未审核/车辆无效'),
('GET /drivers/me/hall','司机，位置及车型由服务端校验','合格可抢订单','未出车'),
('POST /orders/{id}/accept','司机，offer_id可空、expected_version','已接单OrderDTO','已占用/指派无权'),
('POST /offers/{id}/reject','被指派司机，reason','改派状态','指派过期'),
('POST /orders/{id}/arrive','本人司机，expected_version','ARRIVED','状态冲突'),
('POST /orders/{id}/start','本人司机，expected_version','IN_TRIP、started_at','未到达'),
('POST /orders/{id}/end','本人司机，expected_version','账单、WAIT_PAYMENT','实际观测异常'),
('POST /drivers/me/locations','本人司机，坐标、采集时间、source','接收时间','过期/坐标系错误'),
('GET /drivers/me/income','司机，起止时间','汇总及流水','无权限'),
('GET /drivers/me/reviews','司机，分页','评价items','无权限'),
('POST/GET /tickets','相关司乘，order_id、type、content','工单及进度','证据无权')]),
('支付与管理',[
('POST /orders/{id}/payments','乘客，channel','支付尝试及参数','已有在途/金额冲突'),
('GET /payments/{id}','本人或管理员','核实后的状态','对象无权'),
('POST /payment-notifications/{provider}','支付适配器核验来源','确认回执','来源/金额不符'),
('GET/PATCH /admin/accounts/{id}','管理员，status、reason','账户状态与审计号','权限不足'),
('GET/POST /admin/qualifications','管理员，查询或review命令','材料、审核版本','并发版本冲突'),
('GET/POST/PATCH /admin/vehicles','管理员，车辆或车型配置','资源状态','重复车牌'),
('GET /admin/orders','管理员，时间、状态、异常','订单及日志','筛选不合法'),
('POST /admin/tickets/{id}/resolve','管理员，decision、reason','工单结果、审计','非法处置'),
('POST /admin/pricing-versions','管理员，车型、费率、生效区间','不可变新版本','时间重叠'),
('POST /admin/promotions','管理员，活动、版本、额度','活动及版本','额度不足'),
('GET /admin/reports','管理员，range、type','统计图表数据','口径/区间无效'),
('POST /admin/refunds','管理员，工单、支付、金额','退款处理记录','超额/状态未知'),
('POST/GET /admin/algorithm-runs','管理员，type、dataset、config','run_id、状态、结果','数据/模型无效')])
]
for title,items in APIS:
    table(title+'接口',['请求','权限与输入','输出','主要异常'],items,[4.3,4.0,3.1,2.0])
sub('关键DTO')
table('报价请求与响应字段',['字段','类型','规则或含义'],[
['origin/destination','PlaceDTO','地点名、允许节点ID、经纬度、坐标系'],
['vehicle_type_id','字符串ID','必须启用'],
['departure_at','带时区时间','即时取当前，预约取指定未来时刻'],
['promotion_version_id','可空字符串ID','每单最多一项'],
['quote_id / expires_at','ID/时刻','服务端保存快照，初值2分钟有效'],
['route','RouteDTO','边序列、折线、distance_m、network_version、source'],
['service_eta','EtaDTO','duration_s、method、model_version、预计到达时刻'],
['fare','FareDTO','起步、里程、时长、优惠、舍入调整和总额，均为金额字符串']],[4.1,3.5,5.8])
table('订单响应主要字段',['字段','规则'],[
['id、order_no、order_type','不公开内部材料位置或个人凭据'],
['status、display_status、version','保留内部状态，显示状态可合并为等待接单/已接单'],
['appointment_at、dispatch_at、accept_deadline','UTC存储，接口带时区'],
['driver、vehicle','按授权脱敏，仅包含履约必需信息'],
['pickup_route、service_route、eta','各自注明来源、方法和更新时间'],
['estimated_fare、actual_fare、fare_difference','未结算字段为null，未知不写0'],
['payment_status、review_status','与订单状态分别表达'],
['position_source、position_updated_at','REAL/SIMULATED，过期超过15秒时提示']],[5.0,8.4])
p('创建订单仅传quote_id和用车类型等确认信息，费用由服务端重新取得，不信任前端传入的应付金额。预约有效期按BR-03检查，报价变化时返回新报价而不静默以旧价建单。')

h('3.5.3  高德地图服务接口',3)
table('MapPort契约',['操作','输入','输出与降级'],[
['locate()','用户明确授权，浏览器及平台定位环境','坐标、精度、时间。失败后保留手动搜索选点'],
['search(keyword,region)','关键词及服务区域','地点候选与坐标系，高德失败可用本地预设地点'],
['reverseGeocode(point)','坐标及坐标系','地点描述，失败不伪造地址'],
['referenceDriving(origin,dest)','必要起终点信息','参考路线、距离、耗时和source＝AMAP'],
['toDisplayCoordinates(points)','原坐标系及许可转换方式','统一显示坐标或明确错误']],[3.6,4.0,5.8])
p('前端使用高德JS API，Web服务调用经后端适配器封装。JS Key按平台规则配置来源限制，服务端密钥保存在环境变量。具体接口版本、域名/IP限制、可用额度和授权条件在接入联调时核实并记录，本文不承诺免费额度。')
p('自主规划和高德参考路线分别返回，导航可展示分段指引或经用户操作唤起地图App。课程B/S原型不承诺实现完整的移动端语音导航SDK。第三方路线与自主路网不同，页面必须注明路线来源，行程结算以实际观测为准。')

h('3.5.4  短信验证码服务接口',3)
table('SmsPort契约',['方法','输入','输出'],[
['send','手机号、用途、请求标识','provider_ref、发送结果、错误码'],
['verify','challenge_id、code、用途','通过/不通过、消费结果'],
['TestSmsAdapter','同上，显式TEST配置','不发真实短信，仍执行过期、频率及一次使用'],
['RealSmsAdapter','服务账号、模板及渠道配置','实际发送和校验结果，日志脱敏']],[3.3,5.0,5.1])
p('测试验证码仅在教学测试环境按配置展示，生产型配置禁止返回验证码。服务商校验或本地挑战校验的实现通过同一VerificationService封装，必须确保一次消费。真实短信发送前须有可用账号和模板，最终验收是否允许测试模式仍待教师确认。')

h('3.5.5  支付服务接口',3)
table('PaymentPort契约',['方法','关键输入','输出及不确定性'],[
['initiate','订单号、固定金额、渠道请求键','provider_trade_no、支付参数、处理中或明确失败'],
['query','渠道流水或原请求键','可信订单、金额、状态和时间'],
['verifyNotification','原始通知、渠道配置','校验通过后的标准TrustedPaymentResult'],
['refund/queryRefund','原支付、金额、退款幂等键','已确认、处理中、未知或明确失败']],[3.6,4.7,5.1])
p('通知先核验渠道来源，再核对本地订单、金额和交易号。原始通知不直接写为成功。订单确认支付、优惠核销、正常司机收入、状态日志和Outbox同事务提交。对重复通知返回已有回执，不重复结算。')
p('渠道响应丢失时保留UNKNOWN，由Worker按原请求键查询。未确定失败前禁止新建第二笔扣款。真实外部支付无法被数据库回滚，若本地提交失败可由查询和幂等确认恢复。测试支付必须在页面明确标注，不把浏览器按钮直接作为可信成功通知。')

h('3.5.6  位置与状态同步',3)
design('DS-SYNC','实时状态同步与查询恢复','FR-07、17、28、IF-04、NFR-05、21',
'司机出车时每5秒上传一次位置，页面通过WebSocket订阅当前授权订单。推送是状态变化通知，断线后通过GET订单接口读取数据库快照，按version判断新旧，不以最后收到的网络消息直接覆盖更高版本。')
table('推送消息与订阅',['类型','载荷','处理'],[
['authenticate','访问凭据','连接后5秒内鉴权，未通过不接受订阅'],
['subscribe_order','order_id','按乘客本人、履约司机或管理员权限校验'],
['order_changed','event_key、order_id、status、version','同键去重，更低版本丢弃'],
['driver_position','order_id、point、source、collected_at','按时间单调更新，超过15秒标旧'],
['payment_changed','order_id、payment_id、status','仅相关乘客和管理权限接收'],
['resync_required','order_id','重新查询订单快照']],[3.1,5.1,5.2])
p('Worker调用内部POST /internal/events入口，传event_key、order_id和数据库事件编号。入口只绑定受控本机网络，校验环境配置的服务凭据后再从Outbox读取事件，拒绝浏览器直接提交任意状态。此入口只通知，不创建或推进订单。')
p('WebSocket使用WSS，凭据不放URL以免出现在访问日志。断线时以3秒轮询兜底，位置上传和轮询耗时计入5秒状态可见指标。通知Worker至少一次投递，前端按event_key去重。课程单机多API进程时，Outbox统一读取再按连接分发，不能假定不同进程共享内存订阅表。')
p('位置接收服务核对当前履约关系。IN_TRIP阶段在更新driver_location时追加trip_sample，序号按订单去重。课程模拟器由服务端沿路段生成累计米数，真实采样则经连续性、速度及道路匹配校验后累计，不能直接信任浏览器给出的总里程。异常采样标记SUSPECT，计费前核查，接驾阶段只更新位置不累加载客里程。')

