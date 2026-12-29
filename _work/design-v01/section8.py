h('3.8  详细设计分工与需求追踪',page=True)
h('3.8.1  任务分工与交付顺序',3)
table('四人小组设计与实现分工',['成员','牵头工作','交付及交叉评审'],[
['A','SS-O、智能派单、整体订单规则','订单支付、调度、并发、派单实现。C复核司机占用，D复核账目'],
['B','SS-A、SS-P、前端公共组件','注册登录、实名、叫车、预约、分享、评价和导出。A复核订单契约'],
['C','SS-D、路径规划和ETA','司机工作台、位置模拟、Dijkstra、数据生成及RF。A复核算法接口'],
['D','SS-M、非功能、文档与测试整合','审核、异常、规则、优惠、报表与实验展示。B复核前端权限'],
['共同','数据库总关系、DTO、状态枚举、命名及联调','变更由受影响成员共同走查，组长归档评审记录']],[1.0,5.2,7.2])
p('设计阶段安排8学时，建议第1—2学时统一架构、状态和DTO，第3—4学时并行细化类、表和算法，第5—6学时核对跨模块流程，第7—8学时完成评审和基线。该安排是工作顺序建议，具体日期按课程通知填写。')
p('实现先贯通注册、审核、出车、下单、接单、行程、支付和评价，再完成预约、改派、异常、分享导出、统计及两项算法对比。实现优先级仅决定先后，不能删除V0.5已承诺功能。')

h('3.8.2  需求与设计追踪',3)
# 从磁盘当前基线提取编号和名称，避免转录错位。
reqdoc=Document(REQ)
FRS=[];UCS=[]
for tb in reqdoc.tables:
    for row in tb.rows:
        values=[c.text for c in row.cells]
        if re.fullmatch(r'FR-\d{2}',values[0]):FRS.append(values)
        if re.fullmatch(r'UC-[APDMOI]\d{2}',values[0]):UCS.append(values)

FR_MAP={
1:'DS-AUTH',2:'DS-AUTH、DS-ACCESS',3:'DS-AUTH、DS-ACCESS',
4:'DS-CREATE、DS-DIJKSTRA',5:'DS-CREATE',6:'DS-CREATE、DS-SCHEDULE',
7:'DS-SYNC、DS-ETA',8:'DS-CANCEL、DS-TX',9:'DS-PRICING、DS-PAY',
10:'DS-ACCESS、DS-API',11:'DS-API、DS-TX',12:'DS-API、DS-ACCESS',
13:'DS-REVIEW、DS-ACCESS',14:'DS-ACCEPT、DS-ACCESS',15:'DS-ACCEPT',
16:'DS-SCHEDULE、DS-ACCEPT',17:'DS-FARE、DS-SYNC、DS-DIJKSTRA',
18:'DS-PAY、DS-REPORT',19:'DS-REVIEW、DS-API',20:'DS-ACCESS、DS-REVIEW',
21:'DS-REVIEW',22:'DS-REVIEW、DS-ACCESS',23:'DS-REPORT、DS-SYNC',
24:'DS-REVIEW、DS-RECOVERY',25:'DS-PRICING',26:'DS-PRICING、DS-TX',
27:'DS-REPORT',28:'DS-TX、DS-SYNC',29:'DS-SCHEDULE、DS-RECOVERY',
30:'DS-DISPATCH、DS-ACCEPT',31:'DS-DISPATCH',32:'DS-DIJKSTRA',
33:'DS-ETA、DS-PRICING',34:'DS-ETA'}
FR_LOCATION={
1:'3.2、3.5.4',2:'3.5.1、3.7.1',3:'3.3、3.5.2',4:'3.4.2、3.6.2',
5:'3.2、3.5.2',6:'3.2、3.7.3',7:'3.5.6',8:'3.2、3.7.2',
9:'3.4.4、3.5.5',10:'3.3、3.5.2',11:'3.3、3.5.2',
12:'3.5.2、3.7.4',13:'3.3、3.5.2',14:'3.2、3.5.2',
15:'3.2、3.7.2',16:'3.2、3.7.3',17:'3.2、3.5.2、3.6.3',
18:'3.5.5、3.7.4',19:'3.5.2、3.6.3',20:'3.5.2、3.7.1',
21:'3.2、3.5.2',22:'3.3、3.5.2',23:'3.5.2、3.6.4',24:'3.3、3.7.3',
25:'3.3、3.4.4',26:'3.3、3.4.4',27:'3.3.5、3.7.4',28:'3.2、3.7.2',
29:'3.2、3.7.3',30:'3.4.1',31:'3.4.5',32:'3.4.2',33:'3.4.3—4',34:'3.4.5'}
table('全部功能需求追踪',['需求','功能名称','设计编号','位置'],
[[r[0],r[1],FR_MAP[int(r[0][-2:])],FR_LOCATION[int(r[0][-2:])]] for r in FRS],
[1.4,3.8,5.4,2.8])
UC_MAP={
'A':['DS-AUTH','DS-AUTH','DS-AUTH','DS-ACCESS','DS-REVIEW','DS-AUTH'],
'P':['DS-CREATE','DS-CREATE','DS-CREATE、DS-SCHEDULE','DS-SYNC','DS-CANCEL','DS-PAY','DS-API','DS-API','DS-ACCESS','DS-ACCESS'],
'D':['DS-REVIEW','DS-ACCESS','DS-ACCEPT','DS-ACCEPT、DS-SCHEDULE','DS-DIJKSTRA','DS-TX','DS-FARE','DS-REPORT','DS-REVIEW'],
'M':['DS-ACCESS','DS-REVIEW','DS-REVIEW','DS-REPORT','DS-RECOVERY','DS-REVIEW','DS-PRICING','DS-PRICING','DS-REPORT','DS-DISPATCH、DS-ETA'],
'O':['DS-CREATE','DS-SCHEDULE','DS-TX','DS-PAY','DS-PAY','DS-SYNC','DS-SCHEDULE','DS-TX'],
'I':['DS-DISPATCH','DS-DIJKSTRA','DS-DIJKSTRA','DS-ETA、DS-PRICING','DS-DISPATCH','DS-ETA']}
table('全部用例设计分配',['用例','用例名称','设计编号'],
[[r[0],r[1],UC_MAP[r[0][3]][int(r[0][-2:])-1]] for r in UCS],[1.7,6.1,5.6])
BR_MAP=[
('BR-01','DS-AUTH、DS-ACCESS','身份、验证码、角色及归属'),
('BR-02','DS-DIJKSTRA','区域、坐标与道路可达性'),
('BR-03','DS-CREATE、DS-SCHEDULE','预约30分钟后至7天，提前15分钟派单'),
('BR-04','DS-CREATE、DS-TX','请求去重与乘客冲突'),
('BR-05','DS-ACCEPT、DS-TX','司机资格与预约冲突'),
('BR-06','DS-SCHEDULE、DS-RECOVERY','30秒应答及5分钟/出发后10分钟最终超时'),
('BR-07','DS-ACCEPT、DS-TX','同订单及同司机唯一占用'),
('BR-08','DS-TX、DS-CANCEL','完整状态机及终态保护'),
('BR-09','DS-PRICING','载客计价及最终金额舍入'),
('BR-10','DS-PAY','唯一支付、收入和追加退款'),
('BR-11','DS-ACCESS、DS-API','24小时分享及安全导出'),
('BR-12','DS-REVIEW、DS-TX','审核和关键变更留痕'),
('BR-13','DS-PRICING','预估、实际及历史版本'),
('BR-14','DS-PRICING、DS-TX','优惠预留、释放和唯一核销'),
('BR-15','DS-DIJKSTRA、DS-ETA','接驾/送达及预计时刻')]
table('业务规则落点',['规则','设计编号','实现重点'],BR_MAP,[1.3,5.4,6.7])
NFR_MAP={
1:('DS-PERF','分页、索引、查询压测'),2:('DS-PERF','事务和写入响应'),
3:('DS-DISPATCH','批次上限与分段计时'),4:('DS-DIJKSTRA','邻接表及最小堆'),
5:('DS-SYNC','推送和3秒轮询'),6:('DS-SCHEDULE','2秒扫描及重复保护'),
7:('DS-DISPATCH','三场景公平对比'),8:('DS-ETA','独立测试和基准'),
9:('DS-ACCEPT、DS-TX','双向占用和并发竞争'),10:('DS-ACCESS','身份角色及对象归属'),
11:('DS-AUTH、DS-ACCESS','撤销、过期与密码哈希'),12:('DS-ACCESS','文件格式与私有读取'),
13:('DS-PERF、DS-RECOVERY','2小时稳定性及受控重启'),14:('DS-RECOVERY','每日备份及30分钟恢复'),
15:('DS-PRICING、DS-REPORT','Decimal、版本和账目对齐'),16:('DS-PERF','桌面与390像素移动原型'),
17:('DS-ACCESS、DS-API','传输、输入与配置'),18:('DS-ACCESS','脱敏、分享和授权导出'),
19:('DS-PERF','连接池和N+1检查'),20:('DS-TX','业务事实整体提交'),
21:('DS-RECOVERY','外部超时与明确降级'),22:('DS-ACCESS、DS-TX','审计追加和追踪号'),
23:('DS-ARCH','六模块及适配器替换'),24:('DS-API','DTO、错误、金额和时区'),
25:('DS-RECOVERY','锁文件、迁移、数据和启动说明'),26:('DS-PERF','交互反馈与错误恢复')}
table('全部质量需求追踪',['需求','设计编号','验证重点'],
[[f'NFR-{i:02}',*NFR_MAP[i]] for i in range(1,27)],[1.5,5.2,6.7])
p('IF-01—05对应3.5.4、3.5.3、3.5.5、3.5.6及3.5.2的导出契约。UI-01—10对应3.6四组原型和通用反馈。AC-01—16作为后续跨模块验收，具体功能仍须逐项建立测试，不以设计追踪表代替系统实测记录。')

h('3.8.3  设计评审与待落实事项',3)
p('评审检查架构、类和接口、表关系、状态守卫、并发恢复及需求追踪。批准后的变更同步更新图表、接口和测试。')
table('设计初值及评审事项',['事项','本稿处理','落实依据'],[
['地图区域和独立路网','局部区域、上下车节点、80米吸附为初值','全组确认区域和许可数据，完成地图联调'],
['高德API、短信及支付','保留真实接口，开发使用可切换测试服务','平台账号、授权与教师验收意见'],
['派单周期及权重','2秒批次，0.30/0.40/0.15/0.15，固定归一化比例尺','三场景对比及敏感性实验'],
['RF模型与数据规模','100树等为初值，5000条按批次划分','验证集调参及独立测试'],
['报价有效期与会话','2分钟报价、30分钟会话为初值','交互及安全评审，可配置'],
['优惠及退款返还','按V0.5预留/核销，不擅自定义退款后返券','需求变更评审确定后同步'],
['工单终止与退款','管理员核实实际观测与账目后处置','业务走查，不直接覆盖终态'],
['容量与指标','沿用NFR目标，尚无实测通过结论','压测、并发、恢复和算法原始记录']],[3.1,5.6,4.7])

