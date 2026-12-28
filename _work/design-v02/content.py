h('3.3  数据结构设计',page=True)
h('3.3.1  持久类分析',3)
p('账户、司机车辆、订单、规则、支付、评价、工单及算法记录需要持久保存。页面和控制对象不直接建表。路线和ETA以报价快照保留版本，临时成本矩阵与最短路堆只保存在内存。MySQL使用InnoDB、utf8mb4，金额采用DECIMAL，时间统一UTC。')
h('3.3.2  数据库表名清单',3)
table('数据库表名清单',['序号','中文表名','英文表名','用途'],
[[i+1,t.cn,t.name,t.purpose] for i,t in enumerate(TABLES)],[.75,2.5,4.5,5.65])
h('3.3.3  数据库表之间关系',3)
d=Diagram('核心表关系',1000,590)
for x,y,s in [(20,20,'user_account\n用户账户'),(365,20,'driver_profile\n司机档案'),(710,20,'vehicle\n车辆'),
              (20,225,'route_quote\n路线与报价'),(365,225,'ride_order\n行程订单'),(710,225,'pricing_rule_version\n计价版本'),
              (20,435,'payment_record\n支付尝试'),(365,435,'order_status_log\n状态日志'),(710,435,'settlement_entry\n收入流水')]:d.rect(x,y,270,100,s,size=22)
for a in [(290,70,365,70,'1—0..1'),(635,70,710,70,'1—*'),(155,120,445,225,'1—*'),
          (500,120,500,225,'1—*历史单'),(290,275,365,275,'1—*'),(710,275,635,275,'1—*'),
          (365,325,155,435,'1—*'),(500,325,500,435,'1—*'),(635,325,845,435,'1—*')]:d.line(*a,size=18)
figure(d,'核心业务表关系图')
d=Diagram('优惠与工单关系',1000,590)
for x,y,s in [(20,20,'promotion\n活动总额度'),(365,20,'promotion_version\n规则版本'),(710,20,'promotion_quota\n用户限次'),
              (20,225,'promotion_hold\n订单优惠占用'),(365,225,'ride_order\n行程订单'),(710,225,'service_ticket\n投诉与申诉'),
              (20,435,'review\n行程评价'),(365,435,'trip_share\n行程分享'),(710,435,'ticket_event\n工单事件')]:d.rect(x,y,270,100,s,size=22)
for a in [(290,70,365,70,'1—*'),(635,70,710,70,'活动维度'),
          (365,120,155,225,'1—*'),(365,275,290,275,'1—0..1'),(635,275,710,275,'1—*'),
          (365,325,155,435,'1—0..1'),(500,325,500,435,'1—*'),(845,325,845,435,'1—*')]:d.line(*a,size=18)
figure(d,'优惠及服务管理表关系图')
p('订单接单前司机和车辆可空，接单后各绑定一个。一个订单可有多次支付尝试，但在途或成功支付最多一笔，正常收入最多一次。评价和优惠占用按order_id唯一。路网版本一对多关联节点和有向边，材料及证据通过private_file关联。')
h('3.3.4  数据库表的详细清单',3)
p('以下沿用原稿35张表及311个字段。“PK”为主键，“FK→表”表示引用该表主键，“是”为允许NULL。“原值”表示按业务输入提供，日期创建默认UTC。外键默认RESTRICT，历史交易不级联删除。')
# 将较长状态枚举和非局部约束移到表后统一一句，避免同一单元格重复换行。
schema_manifest=[]
for t in TABLES:
    records=[]
    extra=[]
    for i,f in enumerate(t.fields):
        is_pk=f.name in t.indexes[0].split('(',1)[1].split(')')[0].split(',')
        key='PK' if is_pk else ''
        if f.ref:
            key+=('/FK' if key else 'FK')
        rule=f.rule
        if len(rule)>16 or '/' in rule or f.name in ['status','role','order_type','material_type','entry_type','source','eta_method']:
            if rule!='—':extra.append(f.name+'为'+rule)
            rule='见表后' if rule!='—' else '—'
        default={'无':'—','当前UTC':'UTC','GENERATED':'生成列'}.get(f.default,f.default)
        indexed=any(f.name in x.split('(',1)[-1].split(')')[0].split(',') for x in t.indexes)
        records.append([i+1,f.cn,f.name,f.typ,rule,'是' if f.null else '否',default,key or '—','是' if indexed else '否'])
    table(t.cn+'（'+t.name+'）',
          ['序号','字段中文名','字段英文名','类型/精度','取值约束','空否','默认值','PK/FK','索引'],
          records,[.55,1.4,2.8,1.8,2.45,.55,1.0,1.6,1.25])
    # 唯一键和检索键集中一行，FK列的类型语义另集中列表。
    keys=[s for s in t.indexes if not s.startswith('PK')]
    if keys:p('索引为'+'，'.join(keys)+'。')
    refs=[f.name+'→'+f.ref for f in t.fields if f.ref]
    if refs:p('外键为'+'，'.join(refs)+'。')
    if extra:p('约束为'+'，'.join(extra)+'。')
    schema_manifest.append({'table':t.name,'fields':[f.name for f in t.fields]})
p('InnoDB主键为聚集索引，UNIQUE为唯一二级索引，其余为普通索引。未被现有索引左前缀覆盖的外键列由迁移补建支撑索引。评分限1—5，金额非负，优惠预留数与已用数之和不超过总名额，跨行约束在事务内校验。')
p('payment_record.active_order_id为生成列，在CREATED、PROCESSING、UNKNOWN、SUCCEEDED时取order_id，其余为NULL，并建立唯一索引。因此明确失败的历史尝试可保留，同一订单不会同时出现两笔在途或成功支付。计价和优惠版本不可原地改价。')
h('3.3.5  视图设计',3)
table('业务视图',['中文名/英文名','主要列及类型','计算与基本表'],[
['乘客行程 v_passenger_trip','order_id、passenger_id BIGINT；status VARCHAR(24)；actual_fare DECIMAL(10,2)','ride_order联结route_quote，按本人过滤，金额取冻结账单'],
['司机收入 v_driver_income','driver_id BIGINT；business_date DATE；income_amount DECIMAL(16,2)','settlement_entry按司机与业务日期SUM(amount)，含退款冲正'],
['订单监控 v_order_monitor','order_id、driver_id BIGINT；status VARCHAR(24)；accept_deadline DATETIME(3)','ride_order联结driver_profile和vehicle，状态原值及脱敏车辆'],
['日营收 v_payment_daily','business_date DATE；paid_amount、refund_amount、net_revenue DECIMAL(16,2)','支付与退款先分别按确认日期聚合，再算实收减退款，防止重复累计']],[3.6,4.8,5.0])
p('视图用SQL SECURITY INVOKER，接口仍校验身份、归属和角色。列精度按上述声明，DATE按Asia/Shanghai日期计算，空SUM转零；复用原表主键及状态列的类型和宽度。')
h('3.3.6  存储过程与触发器设计',3)
table('数据库程序',['对象','输入或时机','处理'],[
['sp_order_trace','IN order_id BIGINT','返回订单状态日志，不修改业务'],
['sp_driver_income','IN driver_id BIGINT、from/to DATETIME(3)','按[start,end)汇总收入及冲正'],
['trg_status_log_no_update/delete','订单日志BEFORE UPDATE/DELETE','SIGNAL 45000拒绝改写历史'],
['trg_audit_no_update/delete','审计BEFORE UPDATE/DELETE','拒绝改写，变更追加事件']],[4.3,4.4,4.7])
p('业务服务负责状态机、计费和优惠事务，触发器只保护历史，避免重复执行收费逻辑。迁移先建基础表，再补司机、指派与订单的循环外键。')

h('3.4  核心算法与业务控制',page=True)
h('3.4.1  智能派单',3)
p('先过滤资质、车型、出车状态、冲突占用、过期位置和不可达组合，再计算Cᵢⱼ＝0.30dᵢⱼ＋0.40tᵢⱼ＋0.15（1－rⱼ）＋0.15lⱼ。d为接驾米数/10000截断至1，t为接驾秒数/1800截断至1，r＝（评分－1）/4，l为近120分钟履约分钟数/120截断至1。参数为首版初值。')
p('建立订单×司机成本矩阵，为每个订单增加等待列并补虚拟行。等待成本大于整批可行成本变化，禁配成本更大，先最大化可行匹配数，再最小化成本。自主匈牙利实现按“势初始化—寻找最小松弛量—更新势—增广—还原真实匹配”执行，提交前重新校验订单及司机。')
p('每轮最多200单和200司机，每名司机单源Dijkstra复用到各订单的距离，避免逐组合调用高德。匈牙利时间O(K³)、空间O(K²)，K为补齐后的阶数。与就近派单在均衡、高峰、司机分布不均场景使用相同种子对比等待时间、接单成功率和空驶率。')
h('3.4.2  路径规划与ETA',3)
p('路网采用非负长度的有向图。Dijkstra用邻接表和最小堆，从起点逐边松弛，弹出终点后沿前驱恢复路径，复杂度O((V＋E)log V)。同点返回零距离，不可达返回明确错误。高德只提供地图和导航参考，自主规划使用独立许可路网，坐标系统一。')
p('RF以距离、出发小时、星期、工作日、高峰、路段数量、信号灯和历史速度预测分段时长，历史均速法作为基准。计划5000条行程按独立批次划为3500训练、750验证、750测试，初始100棵树、最大深度15、叶节点最少3样本，调参只用验证集。')
p('模型失败回退有效历史均速，无有效依据则标不可预测。标签由实际或独立模拟观测产生，不用预测结果冒充实际。按接驾和送达分别报告MAE、MAPE及零时长/失败样本数，MAE≤3分钟、MAPE≤20%为待验证目标。')
h('3.4.3  计费、并发和恢复',3)
p('应付额＝round_half_up(max(0，起步费＋max(0,D－D₀)×里程单价＋max(0,T－T₀)×时长单价－优惠)，2)。D、T仅含载客公里和分钟。下单锁定规则及优惠版本，预估用路线与ETA，结算用实际记录。接驾不计费，模拟加速用模拟业务时间。')
p('测试规则为8元含3公里、10分钟，超出每公里1.80元、每分钟0.30元，优惠5元。预估12公里28分钟应付24.60元，实际13公里32分钟应付27.60元，差额来自实际里程和时长。')
p('同一事务完成订单、司机占用、优惠、日志和相关结算。固定锁顺序为账户→司机→车辆→订单→活动→用户额度→支付记录，涉及集合时按ID排序。若读取司机归属后发生变化，回滚重读，不反向补锁。接单条件更新和司机行锁共同保证双向唯一占用。')
p('优惠下单预留、取消或未达门槛释放、支付成功核销一次。支付未知按原请求键核实，不能再次扣款。预约和超时任务每2秒扫描，状态条件保证重复执行只生效一次。通知失败可重试，页面断线后查询权威状态。')
h('3.5  接口、界面与实施安排')
table('主要接口与权限',['能力','接口示例','输入与输出'],[
['账户认证','POST /auth/sms、/register、/login','手机号/验证码/凭据 → 会话或字段错误'],
['报价下单','POST /quotes、/orders','地点/车型/时间 → 报价，确认quote_id → 订单'],
['接单履约','POST /orders/{id}/accept、/arrive、/start、/end','订单及版本 → 最新状态/账单/冲突'],
['支付与分享','POST /orders/{id}/payments、/shares','固定金额或受限链接，服务端核实'],
['管理与实验','/admin/qualifications、/pricing-versions、/algorithm-runs','仅管理员审核、发布或运行实验'],
['外部适配','MapPort、SmsPort、PaymentPort','高德、短信及支付，测试与真实实现同契约']],[2.4,5.5,5.5])
p('接口统一/api/v1、JSON与带时区时间，写入使用Idempotency-Key和expected_version。服务端校验角色及对象归属，私有材料限JPG/PNG且≤5MB。WebSocket通知订单变更，断线用3秒轮询恢复；位置5秒上报，超过15秒未更新标过期。部署使用HTTPS/WSS，密钥不进前端和仓库。')
table('主要界面设计',['角色','页面重点'],[
['公共账户','登录、注册、实名、资质上传，验证码间隔与审核理由清楚'],
['乘客','地图与地点表单、即时/预约切换、报价明细；订单详情突出接驾/送达、ETA及来源'],
['司机','出收车、听单与30秒应答、当前任务、到达/开始/结束分步按钮、收入及申诉'],
['管理员','审核、订单监控、异常工单、规则版本、优惠额度、统计与算法结果'],
['通用','桌面1366×768及以上，司乘移动端390像素起；状态有文字、失败可恢复、取消等敏感动作确认']],[2.0,11.4])
table('分工与验收重点',['成员','牵头范围','重点验证'],[
['A','订单支付、整体业务、智能派单','同单50并发、同司机两单、重复支付与收入'],
['B','账户与乘客端','验证码、权限、预约冲突、分享及导出'],
['C','司机端、Dijkstra、ETA','行程观测、不可达、独立测试集和回退'],
['D','平台管理、质量、文档整合','审核、异常、规则优惠、报表对账及恢复']],[.8,5.6,7.0])
p('沿用34项FR及49个UC，本文选8组关键用例绘图，其余功能由子系统职责、类说明、表结构和接口承接。派单与ETA按需求做对比实验，性能按既定环境压测，真实地图、短信和支付需联调。权重、模型参数及运行周期为设计初值，未完成测试的指标不标为已达成。')

