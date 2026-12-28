"""数据库设计元数据。用于正文数据字典和结构校验。"""
from dataclasses import dataclass

@dataclass
class Field:
    name:str
    cn:str
    typ:str
    null:bool=False
    default:str="无"
    ref:str=""
    rule:str="—"

@dataclass
class Table:
    name:str
    cn:str
    purpose:str
    fields:list
    indexes:list
    note:str=""

TABLES=[]
def T(name,cn,purpose,spec,indexes,note=""):
    fs=[]
    for line in spec.strip().splitlines():
        p=line.split("|")
        p+=[""]*(7-len(p))
        n,c,t,nullable,default,ref,rule=p[:7]
        fs.append(Field(n,c,t,nullable=="?",default or "无",ref,rule or "—"))
    TABLES.append(Table(name,cn,purpose,fs,indexes,note))
    return TABLES[-1]

ID="id|主键|BIGINT UNSIGNED||自增||正整数"
CT="created_at|创建时间|DATETIME(3)||当前UTC"
T("user_account","用户账户表","统一保存账户、角色和启停状态。",f"""
{ID}
phone|手机号|VARCHAR(20)||||规范化且唯一
password_hash|密码摘要|VARCHAR(255)||||由成熟密码库生成
role|角色|VARCHAR(16)||||PASSENGER/DRIVER/ADMIN
display_name|显示名|VARCHAR(64)
real_name|实名姓名|VARCHAR(64)|?
identity_status|实名状态|VARCHAR(16)||PENDING||PENDING/APPROVED/REJECTED
status|账户状态|VARCHAR(16)||ACTIVE||ACTIVE/DISABLED
session_version|会话版本|INT UNSIGNED||0
{CT}
""",["PK(id)","uq_account_phone(phone) UNIQUE"],
"管理员由初始化脚本建立。实名材料另存私有文件。证件号码非业务必需时不落库。")
T("auth_session","会话表","实现退出、过期及账户停用后的会话撤销。",f"""
{ID}
account_id|账户|BIGINT UNSIGNED|||user_account.id
token_digest|会话标识摘要|CHAR(64)||||唯一
session_version|签发版本|INT UNSIGNED
expires_at|失效时间|DATETIME(3)
revoked_at|撤销时间|DATETIME(3)|?
{CT}
""",["PK(id)","uq_session_digest(token_digest) UNIQUE","idx_session_account(account_id,expires_at)"],
"JWT有效期初值30分钟。每次请求核对会话及账户版本，具体时限可配置。")
T("sms_challenge","验证码挑战表","管理发送间隔、用途、有效期及一次使用。",f"""
{ID}
phone|手机号|VARCHAR(20)
purpose|用途|VARCHAR(16)||REGISTER
verifier|验证码校验值|VARCHAR(255)||||采用成熟服务端校验方案
sent_at|发送时间|DATETIME(3)
expires_at|过期时间|DATETIME(3)
consumed_at|使用时间|DATETIME(3)|?
provider_ref|服务商流水|VARCHAR(128)|?
mode|服务模式|VARCHAR(8)||TEST||TEST/REAL
""",["PK(id)","idx_sms_phone(phone,purpose,sent_at)"],
"锁定同手机号用途的限流记录后发送。测试模式也必须执行60秒间隔、5分钟有效和一次使用。失败计数及限流由request_dedup扩展元数据记录。")
T("private_file","私有文件表","保存证件或证据文件的位置及归属。",f"""
{ID}
owner_id|所有者|BIGINT UNSIGNED|||user_account.id
storage_key|内部存储键|VARCHAR(255)||||唯一，非公开URL
mime_type|实际类型|VARCHAR(32)||||image/jpeg或image/png
size_bytes|字节数|INT UNSIGNED||||1至5242880
sha256|完整性摘要|CHAR(64)
{CT}
""",["PK(id)","uq_file_key(storage_key) UNIQUE","idx_file_owner(owner_id)"])
T("vehicle_type","车型表","配置可选车型。",f"""
{ID}
code|车型代码|VARCHAR(32)||||唯一
name|车型名|VARCHAR(32)
enabled|启用标记|BOOLEAN||TRUE
{CT}
""",["PK(id)","uq_vehicle_type_code(code) UNIQUE"])
T("driver_profile","司机档案表","维护资格、出车和当前占用。",f"""
{ID}
account_id|账户|BIGINT UNSIGNED|||user_account.id
rating|服务评分|DECIMAL(3,2)||4.00||1至5，冷启动初值
qualification_status|资质状态|VARCHAR(16)||PENDING||PENDING/APPROVED/REJECTED
online|出车标记|BOOLEAN||FALSE
active_vehicle_id|当班车辆|BIGINT UNSIGNED|?||vehicle.id
busy_order_id|在执行订单|BIGINT UNSIGNED|?||ride_order.id
pending_offer_id|有效指派|BIGINT UNSIGNED|?||dispatch_offer.id
version|并发版本|INT UNSIGNED||0
{CT}
""",["PK(id)","uq_driver_account(account_id) UNIQUE","uq_driver_busy(busy_order_id) UNIQUE"],
"循环外键在建表后补加。档案行是司机接单的互斥入口，结束载客行程后释放busy_order_id。")
T("vehicle","车辆表","保存车辆和资质状态。",f"""
{ID}
driver_id|车主司机|BIGINT UNSIGNED|||driver_profile.id
vehicle_type_id|车型|BIGINT UNSIGNED|||vehicle_type.id
plate_no|车牌|VARCHAR(16)||||唯一
approval_status|审核状态|VARCHAR(16)||PENDING||PENDING/APPROVED/REJECTED
enabled|启用标记|BOOLEAN||TRUE
{CT}
""",["PK(id)","uq_vehicle_plate(plate_no) UNIQUE","idx_vehicle_driver(driver_id)"])
T("qualification_submission","资质提交表","保留实名、驾驶证及行驶证的审核版本。",f"""
{ID}
account_id|提交账户|BIGINT UNSIGNED|||user_account.id
vehicle_id|关联车辆|BIGINT UNSIGNED|?||vehicle.id
material_type|材料类型|VARCHAR(24)||||IDENTITY/DRIVING/VEHICLE
file_id|材料文件|BIGINT UNSIGNED|||private_file.id
version_no|提交版本|INT UNSIGNED
status|审核状态|VARCHAR(16)||PENDING||PENDING/APPROVED/REJECTED
reviewer_id|审核人|BIGINT UNSIGNED|?||user_account.id
reviewed_at|审核时间|DATETIME(3)|?
opinion|审核意见|VARCHAR(500)|?
{CT}
""",["PK(id)","idx_qualification(account_id,material_type,version_no)"],
"退回必须填写意见。材料重提新增版本，不能覆盖已经审核的原文件引用。")
T("emergency_contact","紧急联系人表","保存乘客授权维护的联系人。",f"""
{ID}
account_id|乘客|BIGINT UNSIGNED|||user_account.id
name|姓名|VARCHAR(64)
phone|联系方式|VARCHAR(20)
{CT}
""",["PK(id)","idx_contact_account(account_id)"])
T("driver_shift","出车区间表","计算司机在线率和历史负载。",f"""
{ID}
driver_id|司机|BIGINT UNSIGNED|||driver_profile.id
vehicle_id|车辆|BIGINT UNSIGNED|||vehicle.id
online_at|出车时间|DATETIME(3)
offline_at|收车时间|DATETIME(3)|?
eligible_until|资格截止|DATETIME(3)|?
""",["PK(id)","idx_shift_driver(driver_id,online_at)"],
"资格停用时记录截止点，分母按合格司机可服务时间累计。跨查询边界取区间交集。")
T("driver_location","司机最新位置表","提供最新位置和过期判定。","""
driver_id|司机主键|BIGINT UNSIGNED|||driver_profile.id
longitude|经度|DECIMAL(11,7)
latitude|纬度|DECIMAL(10,7)
coord_system|坐标系|VARCHAR(16)||GCJ02
collected_at|采集时间|DATETIME(3)
received_at|接收时间|DATETIME(3)
source|数据来源|VARCHAR(16)||SIMULATED||REAL/SIMULATED
""",["PK(driver_id)","idx_location_time(collected_at)"],
"按采集时间单调更新，迟到数据不得覆盖新数据。超过15秒标记过期。")
T("road_network","路网版本表","登记独立路网及来源许可。",f"""
{ID}
version_tag|版本号|VARCHAR(40)||||唯一
source_name|来源|VARCHAR(200)
license_note|许可说明|VARCHAR(500)
coord_system|坐标系|VARCHAR(16)
region_json|区域边界|JSON
enabled|启用标记|BOOLEAN||FALSE
{CT}
""",["PK(id)","uq_network_version(version_tag) UNIQUE"])
T("road_node","路网节点表","存储交叉口及允许上下车节点。",f"""
{ID}
network_id|路网版本|BIGINT UNSIGNED|||road_network.id
node_code|版本内编号|VARCHAR(32)
name|节点名|VARCHAR(100)
longitude|经度|DECIMAL(11,7)
latitude|纬度|DECIMAL(10,7)
pickup_allowed|可上下车|BOOLEAN||FALSE
""",["PK(id)","uq_node_code(network_id,node_code) UNIQUE","idx_node_network(network_id)"])
T("road_edge","有向路段表","存储道路拓扑及可用的预测属性。",f"""
{ID}
network_id|路网版本|BIGINT UNSIGNED|||road_network.id
from_node_id|起点|BIGINT UNSIGNED|||road_node.id
to_node_id|终点|BIGINT UNSIGNED|||road_node.id
length_m|长度米|DECIMAL(12,3)||||大于0
speed_limit_kmh|限速|DECIMAL(6,2)||||大于0
signal_count|信号灯数|SMALLINT UNSIGNED||0
geometry_json|道路折线|JSON
enabled|启用标记|BOOLEAN||TRUE
""",["PK(id)","idx_edge_from(network_id,from_node_id)"],
"同一物理双向道路存两条有向边。服务校验边的两端属于同一路网。")
T("pricing_rule_version","计价规则版本表","保存按车型生效的不可变规则。",f"""
{ID}
vehicle_type_id|车型|BIGINT UNSIGNED|||vehicle_type.id
version_no|版本号|INT UNSIGNED
base_fare|起步费|DECIMAL(10,2)||||大于等于0
base_distance_km|含里程|DECIMAL(8,3)||||大于等于0
base_duration_min|含时长|DECIMAL(8,3)||||大于等于0
price_per_km|里程单价|DECIMAL(10,4)||||大于等于0
price_per_min|时长单价|DECIMAL(10,4)||||大于等于0
effective_at|生效时间|DATETIME(3)
expires_at|失效时间|DATETIME(3)|?
{CT}
""",["PK(id)","uq_pricing_version(vehicle_type_id,version_no) UNIQUE","idx_pricing_effective(vehicle_type_id,effective_at)"],
"同车型生效区间不得重叠。发布时锁车型行，旧版本仅关闭生效区间，费用参数禁止原地修改。")
T("promotion","优惠活动表","承载跨版本名额和使用总量。",f"""
{ID}
code|活动代码|VARCHAR(32)||||唯一
name|活动名|VARCHAR(64)
total_quota|总名额|INT UNSIGNED||||大于等于0
reserved_count|预留数|INT UNSIGNED||0
used_count|已用数|INT UNSIGNED||0
enabled|启用标记|BOOLEAN||TRUE
{CT}
""",["PK(id)","uq_promotion_code(code) UNIQUE"],
"reserved_count＋used_count不得超过total_quota，变更锁定活动行。")
T("promotion_version","优惠版本表","保存优惠门槛及适用条件。",f"""
{ID}
promotion_id|活动|BIGINT UNSIGNED|||promotion.id
version_no|版本号|INT UNSIGNED
min_fare|最低原价|DECIMAL(10,2)||0.00
discount_amount|优惠金额|DECIMAL(10,2)||||大于等于0
per_user_limit|每人限次|INT UNSIGNED||1
vehicle_type_id|适用车型|BIGINT UNSIGNED|?||vehicle_type.id
valid_from|有效起点|DATETIME(3)
valid_until|有效终点|DATETIME(3)
""",["PK(id)","uq_promotion_version(promotion_id,version_no) UNIQUE"],
"本版只实现固定金额减免，原价须达门槛。按下单时有效性锁定版本，结束时仅复核金额门槛。")
T("promotion_quota","用户优惠额度表","串行校验每人限次。","""
promotion_id|活动主键|BIGINT UNSIGNED|||promotion.id
account_id|账户主键|BIGINT UNSIGNED|||user_account.id
reserved_count|预留次数|INT UNSIGNED||0
used_count|核销次数|INT UNSIGNED||0
""",["PK(promotion_id,account_id)"],
"并发先锁活动，再锁用户额度。同一活动不同规则版本共用额度。")
T("route_quote","路线与报价快照表","保存路线、时间预测及下单报价。",f"""
{ID}
account_id|请求账户|BIGINT UNSIGNED|||user_account.id
network_id|路网|BIGINT UNSIGNED|||road_network.id
route_kind|路线阶段|VARCHAR(16)||||PICKUP/SERVICE
from_node_id|起点|BIGINT UNSIGNED|||road_node.id
to_node_id|终点|BIGINT UNSIGNED|||road_node.id
locations_json|地点快照|JSON||||地址、坐标、坐标系
edge_ids_json|路段顺序|JSON
distance_m|路径长度|DECIMAL(12,3)
departure_at|预测出发时刻|DATETIME(3)
duration_s|预计秒数|DECIMAL(12,3)|?
eta_method|预测方法|VARCHAR(24)||||RF/HISTORICAL/UNAVAILABLE
model_version|模型版本|VARCHAR(64)|?
pricing_rule_id|计价版本|BIGINT UNSIGNED|?||pricing_rule_version.id
promotion_version_id|优惠版本|BIGINT UNSIGNED|?||promotion_version.id
fare_json|预估明细|JSON|?|||金额为十进制字符串
source|路线来源|VARCHAR(24)||SELF_DIJKSTRA
expires_at|报价失效|DATETIME(3)
{CT}
""",["PK(id)","idx_quote_owner(account_id,created_at)"],
"金额和优惠只用于送达报价。下单锁定前再次校验，不修改原快照。高德参考路线独立展示，不写入自主算法标签。")
T("ride_order","行程订单表","统一保存即时及预约订单的事实。",f"""
{ID}
order_no|业务单号|VARCHAR(32)||||唯一
passenger_id|乘客|BIGINT UNSIGNED|||user_account.id
driver_id|司机|BIGINT UNSIGNED|?||driver_profile.id
vehicle_id|车辆|BIGINT UNSIGNED|?||vehicle.id
vehicle_type_id|车型|BIGINT UNSIGNED|||vehicle_type.id
quote_id|下单报价|BIGINT UNSIGNED|||route_quote.id
pricing_rule_id|锁定计价版本|BIGINT UNSIGNED|||pricing_rule_version.id
promotion_version_id|锁定优惠版本|BIGINT UNSIGNED|?||promotion_version.id
order_type|用车类型|VARCHAR(16)||||IMMEDIATE/RESERVATION
status|内部状态|VARCHAR(24)||||见订单状态表
appointment_at|预约出发|DATETIME(3)|?
dispatch_at|派单触发|DATETIME(3)
accept_deadline|最终接单期限|DATETIME(3)
accepted_at|接单时间|DATETIME(3)|?
arrived_at|到达上车点|DATETIME(3)|?
started_at|载客开始|DATETIME(3)|?
ended_at|载客结束|DATETIME(3)|?
estimated_end_at|预估结束|DATETIME(3)
actual_distance_m|实际载客米数|DECIMAL(12,3)|?
actual_duration_s|实际载客秒数|DECIMAL(12,3)|?
fare_detail_json|结算明细|JSON|?
actual_fare|最终应付|DECIMAL(10,2)|?
paid_at|成功支付时间|DATETIME(3)|?
cancel_reason|取消原因|VARCHAR(200)|?
version|并发版本|INT UNSIGNED||0
{CT}
""",["PK(id)","uq_order_no(order_no) UNIQUE","idx_order_passenger(passenger_id,created_at)","idx_order_driver(driver_id,created_at)","idx_order_schedule(status,dispatch_at)","idx_order_timeout(status,accept_deadline)"],
"订单主键作全链路关联。预约时间非空约束由CHECK校验。历史订单不得物理删除。")
T("dispatch_offer","指派记录表","保存每轮指派及司机应答。",f"""
{ID}
order_id|订单|BIGINT UNSIGNED|||ride_order.id
driver_id|被指派司机|BIGINT UNSIGNED|||driver_profile.id
round_no|轮次|INT UNSIGNED
status|应答状态|VARCHAR(16)||PENDING||PENDING/ACCEPTED/REJECTED/EXPIRED/VOID
deadline|应答截止|DATETIME(3)
algorithm_version|算法版本|VARCHAR(64)
cost_json|成本分量|JSON
responded_at|应答时间|DATETIME(3)|?
{CT}
""",["PK(id)","idx_offer_order(order_id,round_no)","idx_offer_expire(status,deadline)"],
"活动指派通过司机pending_offer_id和锁定订单约束，不用UNIQUE(driver_id)限制历史记录。")
T("order_status_log","订单状态日志表","追加记录每次订单状态迁移。",f"""
{ID}
order_id|订单|BIGINT UNSIGNED|||ride_order.id
from_status|原状态|VARCHAR(24)|?
to_status|新状态|VARCHAR(24)
actor_id|操作账户|BIGINT UNSIGNED|?||user_account.id
event_key|事件幂等键|VARCHAR(100)||||唯一
reason|原因|VARCHAR(500)
occurred_at|业务时间|DATETIME(3)
{CT}
""",["PK(id)","uq_status_event(event_key) UNIQUE","idx_status_order(order_id,id)"],
"actor_id为空代表系统任务，原因记录任务标识。数据库触发器拒绝修改与删除。")
T("trip_sample","载客轨迹采样表","保存实际里程和时长的观测依据。",f"""
{ID}
order_id|订单|BIGINT UNSIGNED|||ride_order.id
seq_no|订单内序号|INT UNSIGNED
longitude|经度|DECIMAL(11,7)
latitude|纬度|DECIMAL(10,7)
sampled_at|业务采样时间|DATETIME(3)
cumulative_m|累计载客米数|DECIMAL(12,3)||||单调非减
source|观测来源|VARCHAR(16)||SIMULATED||REAL/SIMULATED
quality|质量|VARCHAR(16)||VALID||VALID/SUSPECT
""",["PK(id)","uq_trip_seq(order_id,seq_no) UNIQUE"],
"接驾轨迹不累加到此表的载客里程。观测缺失或跳点标SUSPECT并暂停自动结算。")
T("payment_record","支付记录表","保留支付尝试及可信结果。",f"""
{ID}
order_id|订单|BIGINT UNSIGNED|||ride_order.id
request_key|请求幂等键|VARCHAR(100)||||唯一
provider|渠道|VARCHAR(24)||TEST
provider_trade_no|渠道流水|VARCHAR(128)|?
amount|请求金额|DECIMAL(10,2)
status|支付状态|VARCHAR(16)||CREATED||CREATED/PROCESSING/UNKNOWN/FAILED/SUCCEEDED
confirmed_at|确认成功时间|DATETIME(3)|?
active_order_id|活动或成功订单|BIGINT UNSIGNED|?|||生成列，非手工写入
{CT}
""",["PK(id)","uq_payment_request(request_key) UNIQUE","uq_payment_trade(provider,provider_trade_no) UNIQUE","uq_payment_active(active_order_id) UNIQUE"],
"生成列在CREATED、PROCESSING、UNKNOWN、SUCCEEDED时取order_id，其余为NULL，保证每单至多一个在途或成功支付。零元订单由服务端按同样幂等流程确认。")
T("refund_record","退款处理表","保留经确认的退款事实。",f"""
{ID}
payment_id|原支付|BIGINT UNSIGNED|||payment_record.id
request_key|退款幂等键|VARCHAR(100)||||唯一
amount|退款金额|DECIMAL(10,2)||||大于0
status|处理状态|VARCHAR(16)||PENDING||PENDING/CONFIRMED/FAILED/UNKNOWN
provider_ref|渠道参考|VARCHAR(128)|?
confirmed_at|确认时间|DATETIME(3)|?
{CT}
""",["PK(id)","uq_refund_request(request_key) UNIQUE"],
"仅管理员按异常工单处置。本版不增加乘客自助退款承诺，测试或真实确认方式与支付适配器一致。累计确认退款不得超过成功收款。")
T("settlement_entry","结算流水表","保存司机正常入账及退款冲正。",f"""
{ID}
order_id|订单|BIGINT UNSIGNED|||ride_order.id
driver_id|司机|BIGINT UNSIGNED|||driver_profile.id
entry_type|流水类型|VARCHAR(16)||||INCOME/REFUND
reference_id|来源编号|BIGINT UNSIGNED||||支付或退款记录ID
amount|有符号金额|DECIMAL(10,2)||||收入非负，退款非正
occurred_at|确认时间|DATETIME(3)
""",["PK(id)","uq_settlement_source(entry_type,reference_id) UNIQUE","idx_income_driver(driver_id,occurred_at)"],
"正常收入每单一次，由支付唯一成功保证。退款追加负数流水，原流水不改写，本版不计平台抽成。")
T("promotion_hold","优惠占用表","跟踪订单名额生命周期。",f"""
{ID}
order_id|订单|BIGINT UNSIGNED|||ride_order.id
promotion_version_id|优惠版本|BIGINT UNSIGNED|||promotion_version.id
account_id|乘客|BIGINT UNSIGNED|||user_account.id
status|占用状态|VARCHAR(16)||RESERVED||RESERVED/RELEASED/CONSUMED
released_reason|释放原因|VARCHAR(100)|?
changed_at|最后变化|DATETIME(3)
""",["PK(id)","uq_hold_order(order_id) UNIQUE"],
"预留、释放或核销与订单及额度在同一事务提交。支付失败保持预留，取消或未达门槛释放。")
T("review","行程评价表","保存已支付订单的一次评价。",f"""
{ID}
order_id|订单|BIGINT UNSIGNED|||ride_order.id
passenger_id|评价人|BIGINT UNSIGNED|||user_account.id
driver_id|被评价司机|BIGINT UNSIGNED|||driver_profile.id
score|分数|TINYINT UNSIGNED||||1至5
content|文字|VARCHAR(1000)|?
{CT}
""",["PK(id)","uq_review_order(order_id) UNIQUE","idx_review_driver(driver_id,created_at)"])
T("service_ticket","服务工单表","统一处理投诉、爽约、申诉及异常终止。",f"""
{ID}
order_id|订单|BIGINT UNSIGNED|||ride_order.id
creator_id|提交人|BIGINT UNSIGNED|||user_account.id
ticket_type|类型|VARCHAR(24)||||COMPLAINT/NO_SHOW/APPEAL/TERMINATE
status|工单状态|VARCHAR(16)||OPEN||OPEN/PROCESSING/RESOLVED
valid_complaint|有效投诉标记|BOOLEAN|?|||仅投诉工单由处置人确认
content|原始诉求|TEXT
handler_id|处理人|BIGINT UNSIGNED|?||user_account.id
result|处置结果|TEXT|?
{CT}
""",["PK(id)","idx_ticket_order(order_id)","idx_ticket_status(status,created_at)"])
T("ticket_event","工单事件表","追加证据及处置过程。",f"""
{ID}
ticket_id|工单|BIGINT UNSIGNED|||service_ticket.id
actor_id|操作者|BIGINT UNSIGNED|||user_account.id
file_id|证据文件|BIGINT UNSIGNED|?||private_file.id
event_type|动作|VARCHAR(24)
content|事件说明|TEXT
{CT}
""",["PK(id)","idx_ticket_event(ticket_id,id)"])
T("trip_share","行程分享表","管理受限链接、撤销及过期。",f"""
{ID}
order_id|订单|BIGINT UNSIGNED|||ride_order.id
token_digest|分享标识摘要|CHAR(64)||||唯一
expires_at|过期时刻|DATETIME(3)
revoked_at|撤销时间|DATETIME(3)|?
{CT}
""",["PK(id)","uq_share_digest(token_digest) UNIQUE","idx_share_order(order_id)"])
T("audit_event","管理审计表","追加记录审核、配置及敏感管理动作。",f"""
{ID}
actor_id|操作者|BIGINT UNSIGNED|?||user_account.id
object_type|对象类型|VARCHAR(32)
object_id|对象编号|VARCHAR(64)
action|动作|VARCHAR(32)
change_json|脱敏前后值|JSON
reason|原因|VARCHAR(500)
trace_id|追踪号|VARCHAR(64)
{CT}
""",["PK(id)","idx_audit_object(object_type,object_id,created_at)"],
"写入后禁止普通业务更新或删除，不存验证码、密码或完整证件内容。")
T("algorithm_run","算法实验表","登记配置、数据集和可复现实验结果。",f"""
{ID}
run_type|实验类型|VARCHAR(16)||||DISPATCH/ETA/ROUTE
dataset_version|数据版本|VARCHAR(64)
config_json|算法及种子|JSON
status|执行状态|VARCHAR(16)||CREATED
metrics_json|评价指标|JSON|?
artifact_path|内部结果位置|VARCHAR(255)|?
started_at|开始时间|DATETIME(3)|?
ended_at|结束时间|DATETIME(3)|?
""",["PK(id)","idx_run_type(run_type,started_at)"],
"结果文件包含输入清单、逐样本输出、数据摘要及失败原因。界面没有实测结果时显示未验证。")
T("outbox_event","待通知事件表","提交业务后可靠重试通知。",f"""
{ID}
event_key|事件键|VARCHAR(100)||||唯一
aggregate_id|订单编号|BIGINT UNSIGNED|||ride_order.id
event_type|事件类型|VARCHAR(32)
payload_json|必要载荷|JSON
published_at|发送时间|DATETIME(3)|?
attempts|尝试次数|INT UNSIGNED||0
{CT}
""",["PK(id)","uq_outbox_key(event_key) UNIQUE","idx_outbox_pending(published_at,id)"],
"页面通知允许重复投递，按事件键去重。通知失败不回滚已提交订单。")
T("request_dedup","请求与限流记录表","序列化重复请求并重放已完成结果。",f"""
{ID}
account_scope|调用者范围|VARCHAR(64)||||账户ID或匿名手机号范围
action|动作|VARCHAR(32)
request_key|请求标识|VARCHAR(100)
payload_digest|请求内容摘要|CHAR(64)
status|处理状态|VARCHAR(16)||PROCESSING
result_json|可重放结果|JSON|?
expires_at|保留截止|DATETIME(3)
{CT}
""",["PK(id)","uq_dedup(account_scope,action,request_key) UNIQUE"],
"同键不同内容返回409。写操作去重与业务同事务，支付永久事实由payment_record约束，不依赖短期去重记录。")
BY_NAME={t.name:t for t in TABLES}

