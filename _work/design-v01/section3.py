h('3.3  数据结构设计',page=True)
h('3.3.1  持久类分析',3)
p('数据库采用MySQL 8.4及InnoDB，字符集utf8mb4。事务内存储业务事实，路网及模型文件采用带版本的只读缓存。全部时间使用DATETIME(3)保存UTC，金额使用DECIMAL，应用用Decimal计算。')
table('分析类到持久化对象的映射',['分析对象','持久化设计','处理依据'],[
['账户与会话','user_account、auth_session、sms_challenge','角色、撤销及验证码有效期需重启后保持'],
['司机与车辆','driver_profile、vehicle、vehicle_type、driver_shift','记录资格、占用及在线区间'],
['材料与证据','qualification_submission、private_file','文件独立存储，库内保留权限及版本'],
['路线与ETA','road_network/node/edge、route_quote','图缓存可重建，报价快照必须持久保留'],
['订单与预约','ride_order、dispatch_offer、order_status_log','即时与预约共用订单，指派和状态变化另记'],
['计价和优惠','pricing_rule_version、promotion及版本/额度/占用','历史版本不可变，核销可追踪'],
['支付与收入','payment_record、refund_record、settlement_entry','多次尝试、一笔成功及追加冲正'],
['评价、工单、分享','review、service_ticket、ticket_event、trip_share','拥有独立生命周期'],
['控制对象和界面','不直接建业务表','服务只协调行为'],
['临时计算结果','匹配矩阵、堆、特征向量保存在内存','必要输入输出写实验记录，不全量存临时变量']],[3.1,5.5,4.8])
p('关系设计满足单一事实来源。计价、优惠和报价快照属于有意保留的历史冗余，其用途是防止配置变化改写旧账单。当前司机位置与完整载客轨迹分表，避免查询当前点时扫描历史采样。')

h('3.3.2  数据库表名清单',3)
table('数据库表名清单',['序号','中文表名','英文表名','表功能说明'],
[[i+1,t.cn,t.name,t.purpose] for i,t in enumerate(TABLES)],[.8,2.4,4.5,5.7])
p('所有外键默认RESTRICT，业务历史不级联物理删除。仅过期会话、无订单关联的失效报价和临时文件可按保留策略清理。订单日志、审计和支付原始事实不进入普通清理任务。')

h('3.3.3  数据库表之间关系',3)
d=Diagram('数据库核心关系图',1000,830)
boxes=[
(20,25,'user_account\n账户'),(365,25,'driver_profile\n司机档案'),(710,25,'vehicle\n车辆'),
(20,295,'route_quote\n路线及报价'),(365,295,'ride_order\n行程订单'),(710,295,'pricing_rule_version\n计价版本'),
(20,565,'payment_record\n支付记录'),(365,565,'order_status_log\n状态日志'),(710,565,'settlement_entry\n收入流水')]
for x,y,t in boxes:d.rect(x,y,270,115,t,22)
for a in [(290,85,365,85,'1 — 0..1'),(635,85,710,85,'1 — *'),(155,140,445,295,'1乘客 — *单'),(500,140,500,295,'0..1司机 — *历史单'),(290,350,365,350,'1 — *'),(710,350,635,350,'1 — *'),(365,410,155,565,'1 — *尝试'),(500,410,500,565,'1 — *'),(635,410,845,565,'1 — *')]:d.line(*a,size=19)
d.text(10,725,980,85,'订单接单前司机及车辆为空。成功支付和正常收入各至多一次，\n该限制由唯一约束与业务事务共同保证。',22)
fig(d,'核心交易表关系图')
d=Diagram('数据库优惠与工单关系图',1000,820)
for x,y,t in [
(20,30,'promotion\n活动总额度'),(365,30,'promotion_version\n活动规则版本'),(710,30,'promotion_quota\n活动＋账户额度'),
(20,300,'promotion_hold\n订单优惠占用'),(365,300,'ride_order\n订单'),(710,300,'service_ticket\n异常/投诉/申诉'),
(20,570,'review\n一次评价'),(365,570,'trip_share\n受限分享'),(710,570,'ticket_event\n证据与处置')]:d.rect(x,y,270,115,t,22)
for a in [(290,85,365,85,'1 — *'),(635,85,710,85,'活动维度'),(365,140,155,300,'1 — *'),(365,355,290,355,'1 — 0..1'),(635,355,710,355,'1 — *'),(500,415,155,570,'1 — 0..1'),(500,415,500,570,'1 — *'),(845,415,845,570,'1 — *')]:d.line(*a,size=19)
d.text(10,725,980,70,'road_network 1—* road_node/road_edge，材料与文件、实验结果另见字段外键。',22)
fig(d,'优惠、评价及工单表关系图')
table('主要关系及完整性',['关系','约束与实施位置'],[
['账户—司机','account_id唯一，一个账户最多一份司机档案'],
['司机—车辆','一个司机可登记多车，当班只选一辆合格车辆'],
['订单—支付','一对多尝试，在途或成功记录的生成列唯一'],
['订单—优惠占用','order_id唯一，同单至多一项优惠'],
['活动—用户额度','promotion_id与account_id联合主键，跨版本共用'],
['订单—评价','order_id唯一，仅支付完成后可写入'],
['路网—节点—边','边的两端必须属于同一network_id，由导入及发布校验'],
['司机—订单双向引用','driver_profile.busy_order_id是当前占用，历史由订单driver_id查询'],
['审核/工单—文件','上传账户和文件访问权须由服务层再次校验']],[3.6,9.8])

h('3.3.4  数据库表的详细清单',3)
p('以下字段表保留指导书要求的九列。主键、唯一键和普通索引在各表后列出，名称均为设计名。“无”表示必须显式提供或不设置默认值，“空否”为“是”时允许NULL。引用列在最终迁移中建立外键。')
for t in TABLES:
    fs=[]
    primary=t.indexes[0]
    for i,f in enumerate(t.fields):
        key='主键' if re.search(r'\b'+re.escape(f.name)+r'\b',primary) else ''
        if f.ref:key=(key+'／' if key else '')+'外键'
        indexed=any(f.name in x.split('(',1)[-1].split(')')[0].split(',') for x in t.indexes)
        fs.append([i+1,f.cn,f.name,f.typ,f.rule,'是' if f.null else '否',f.default,key or '—','是' if indexed else '否'])
    table(t.cn+'（'+t.name+'）',
          ['序号','字段中文名','字段英文名','类型、宽度、精度','取值约束','空否','默认值','主键/外键','索引否'],fs,
          [.6,1.35,2.65,2.0,2.15,.6,1.15,1.6,1.3])
    p('索引与键为'+'，'.join(t.indexes)+'。')
    refs=[f.name+' → '+f.ref for f in t.fields if f.ref]
    if refs:p('外键对应关系为'+'，'.join(refs)+'。')
    if t.note:p(t.note)
p('InnoDB主键为聚集索引，UNIQUE为唯一二级索引，idx_为普通二级索引。所有外键列建立支撑索引，若上表复合索引左前缀已覆盖则复用，否则迁移生成idx_表名_列名。CHECK约束用于非负金额、有效评分、枚举值、时间先后和优惠计数，不能用CHECK代替跨行时间冲突校验。')
p('payment_record.active_order_id定义为CASE WHEN status IN（CREATED, PROCESSING, UNKNOWN, SUCCEEDED）THEN order_id ELSE NULL END的STORED生成列。MySQL允许唯一索引中有多行NULL，因此确定失败的历史尝试可以并存。实现时用带引号的合法状态文字生成DDL。')
p('单表不能直接用普通唯一索引表达任意时间区间不重叠。预约冲突以锁定乘客或司机档案行后查询交叠区间实现，同一事务包含冲突检查与写入。所有历史外键均禁止指向已物理删除记录。')

h('3.3.5  视图设计',3)
p('视图采用SQL SECURITY INVOKER，不把视图当作租户隔离机制。应用使用受限数据库账户，调用视图后仍按当前账户补充WHERE条件。管理员统计接口单独授权，不能接受前端自行传入任意用户编号绕过归属检查。')
VIEWS=[
('v_passenger_trip','乘客行程视图','ride_order、route_quote、vehicle',[
['order_id','订单ID','BIGINT UNSIGNED','ride_order.id原值'],
['passenger_id','乘客ID','BIGINT UNSIGNED','用于服务端归属过滤'],
['status','状态','VARCHAR(24)','ride_order.status'],
['route_summary','路线摘要','VARCHAR(200)','报价中起终点地址拼接'],
['estimated_fare','预估费','DECIMAL(10,2)','报价快照金额转十进制'],
['actual_fare','实付前应付','DECIMAL(10,2)','ride_order.actual_fare，未结算为空']]),
('v_driver_income','司机收入日视图','settlement_entry',[
['driver_id','司机ID','BIGINT UNSIGNED','按司机分组'],
['business_date','业务日期','DATE','occurred_at按Asia/Shanghai转日期'],
['income_amount','净收入','DECIMAL(16,2)','SUM(amount)，含已确认冲正'],
['entry_count','流水数','BIGINT','COUNT(*)'],
['order_count','正常单数','BIGINT','COUNT DISTINCT正常收入order_id']]),
('v_order_monitor','订单监控视图','ride_order、driver_profile、vehicle',[
['order_id','订单ID','BIGINT UNSIGNED','订单主键'],
['status','状态','VARCHAR(24)','原始内部状态'],
['driver_id','司机ID','BIGINT UNSIGNED','可空'],
['vehicle_plate','脱敏车牌','VARCHAR(16)','按界面授权脱敏'],
['dispatch_at','派单时刻','DATETIME(3)','原值UTC'],
['accept_deadline','最终接单期限','DATETIME(3)','原值UTC']]),
('v_payment_daily','实收日视图','payment_record、refund_record',[
['business_date','业务日期','DATE','成功支付/退款确认时间转业务日期'],
['paid_amount','实收总额','DECIMAL(16,2)','先按日聚合成功收款'],
['refund_amount','已退总额','DECIMAL(16,2)','先按日聚合确认退款'],
['net_revenue','净营收','DECIMAL(16,2)','实收总额减已退总额']])
]
for name,cn,base,rs in VIEWS:
    table(cn+'（'+name+'）',['英文列名','中文列名','类型与精度','算法及来源'],rs,[3.0,2.1,3.0,5.3])
    p('基本表为'+base+'。空值遵从基本字段，金额SUM结果用COALESCE转零。')
p('支付和退款先分别聚合后关联日期，避免一笔支付多次退款导致支付额被联接重复累加。成交率和投诉率按创建时间选取订单队列后单独统计，不能直接用营收日期视图推算。')

h('3.3.6  存储过程与触发器设计',3)
p('业务状态机、费用计算、核销和事务由应用服务统一执行。数据库程序承担查询封装及历史保护，防止同一业务在触发器和服务中各执行一次。')
table('数据库程序设计',['对象','参数或触发时机','具体行为'],[
['sp_order_trace','IN p_order_id BIGINT UNSIGNED','按order_status_log.id顺序返回时间、状态、操作者及原因，不改数据'],
['sp_driver_income','IN p_driver_id、p_from、p_to','按UTC半开区间筛选结算流水，返回正向收入、退款冲正和净收入'],
['trg_status_log_no_update','BEFORE UPDATE ON order_status_log','SIGNAL SQLSTATE 45000，拒绝覆盖历史'],
['trg_status_log_no_delete','BEFORE DELETE ON order_status_log','SIGNAL SQLSTATE 45000，拒绝删除历史'],
['trg_audit_no_update','BEFORE UPDATE ON audit_event','拒绝普通更新，变更追加新事件'],
['trg_audit_no_delete','BEFORE DELETE ON audit_event','拒绝普通删除，保留处置证据']],[3.5,4.2,5.7])
p('程序执行权限授予应用专用角色，接口鉴权发生在调用前。触发器的保护范围是正常业务账户，不宣称能够约束数据库超级管理员。计价版本的费用列通过仓储和数据库列权限限制修改，关闭旧版本生效区间采用受审计的发布操作。')
p('验证数据库程序时应覆盖空结果、边界时间、跨日区间、重复调用以及直接修改日志的拒绝结果。迁移脚本须包含创建、回滚顺序，先创建基础表，再补齐司机、指派和订单的循环外键。')

