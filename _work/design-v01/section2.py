h('3.2  系统设计',page=True)
h('3.2.1  体系结构设计',3)
sub('（一）候选方案与选择依据')
p('系统运行形态采用B/S，应用内部按模块和层次组织。B/S与MVC分别描述访问方式和代码组织，可以同时采用。架构对比在相同部署维度展开，以四人小组、单台开发机和课程时限为约束。')
table('系统架构方案对比',['考量','方案A 模块化单体','方案B 微服务'],[
['功能组织','六个模块共用应用与数据库','账户、订单、算法等独立服务'],
['一致性','接单、优惠、支付可用本地事务','跨服务协调及重试复杂'],
['性能','进程内调用，批量计算避免网络往返','可独立扩容，但增加网络开销'],
['部署环境','一台4核16GB开发机即可验证','需要服务发现和更多运维资源'],
['安全与法律','集中授权、日志和个人信息边界','须增加服务间认证和分散数据治理'],
['成本与维护','适合4人课程开发，模块接口便于分工','适合更大规模，当前维护成本偏高'],
['结论','采用A，以明确模块契约控制耦合','作为扩展方向']],[2.0,5.7,5.7])
p('客户端选择浏览器以减少安装和升级成本。采用Vue前端与FastAPI接口分离，后台按路由、应用服务、领域对象、仓储和适配器分层。计算密集的派单与模型预测不在异步请求事件循环内长时间运行，使用工作线程或独立任务进程。')
table('主要技术选择',['领域','采用方案','取舍与约束'],[
['前端','Vue 3、TypeScript、Vite、Element Plus','三角色复用表单和状态组件，ECharts展示统计'],
['后端','Python 3.12、FastAPI、Pydantic','便于集成算法和生成OpenAPI，输入统一校验'],
['数据库','MySQL 8.4、InnoDB','支持事务、行锁和唯一约束，采用SQLAlchemy及Alembic'],
['数据库对比','MySQL优先，PostgreSQL为对比方案','本版无复杂GIS查询需求，按既定团队栈降低迁移成本'],
['算法','自主匈牙利、Dijkstra，scikit-learn随机森林','SciPy和NetworkX用于参考验证，不能代替自主代码'],
['调度与推送','独立调度进程、WebSocket加查询兜底','数据库事实统一，避免每个API进程重复无约束启动任务'],
['外部服务','高德地图、短信、支付适配器','同契约测试实现，额度和真实验收方式待确认']],[2.0,5.0,6.4])
design('DS-ARCH','总体架构','FR-01—34、NFR-23—25',
'逻辑模块沿用SS-A、SS-P、SS-D、SS-M、SS-O、SS-I。角色入口只编排交互，订单唯一占用、计价、支付和日志集中在SS-O。SS-I返回计算建议，不能直接修改订单。跨模块写入通过应用服务完成，仓储不越过模块写入其他聚合。')
d=grid('逻辑包图',[
'«package» SS-A\naccount_auth\n注册、认证、资料',
'«package» SS-P\npassenger\n乘客操作与展示',
'«package» SS-D\ndriver\n司机操作与履约',
'«package» SS-M\nmanagement\n审核、规则、报表',
'«package» SS-O\norder_payment\n订单唯一事实与事务',
'«package» SS-I\nintelligence\n派单、路线、ETA',
'«package» adapters\n高德、短信、支付',
'«package» persistence\n仓储与工作单元',
'«package» common\n配置、时钟、鉴权'],[(1,0,'认证'),(2,4,'接单履约'),(1,4,'建单'),(3,4,'处置'),(4,5,'计算'),(4,6,'支付适配'),(4,7,'事务'),(5,8,'只读配置')],notes='业务依赖由上到下，外部适配器通过接口注入。角色模块均受公共认证约束。')
fig(d,'系统逻辑架构包图','图中箭头表示依赖。司机与乘客入口都调用订单应用服务，不能各自建立另一套订单状态。')
d=grid('系统组件图',[
'«component» Web UI\nVue静态资源\n乘客、司机、管理员',
'«component» API\nFastAPI路由\nREST与WebSocket',
'«component» Algorithm\n纯计算接口\n只读路网与模型',
'«component» Worker\n预约、超时、核实\n事件通知',
'«component» Storage\nMySQL、私有文件\n事务与版本',
'«component» Providers\n高德、短信、支付\n可切换适配器'],[(0,1,'HTTPS/JSON'),(1,2,'Python接口'),(1,4,'SQL/文件'),(3,4,'扫描与写入'),(2,5,'不逐对调地图'),(1,5,'适配器')],notes='算法组件与业务服务可在同一后端部署单元，组件划分不意味着微服务。')
# 纯计算组件不直接访问高德。
d.ops=[o for o in d.ops if not(o['op']=='line' and o.get('label')=='不逐对调地图')]
fig(d,'系统组件与接口','Web前端用高德JS API显示地图，后端封装受保护的Web服务调用。自主算法输入来自本地路网与快照。')
d=Diagram('系统部署图',1000,790)
d.rect(40,20,920,115,'«device» 用户终端\n桌面或移动浏览器，Vue前端，高德JS API',24)
d.rect(40,235,570,180,'«node» 应用节点\n静态资源/HTTPS入口\nFastAPI进程＋独立调度进程\n算法线程池、模型与路网只读缓存',24)
d.rect(690,235,270,180,'«external» 第三方服务\n高德地图\n短信服务\n支付服务',23)
d.rect(40,535,420,150,'«database» MySQL 8.4\nInnoDB业务表、日志、Outbox',24)
d.rect(550,535,410,150,'«artifact» 私有文件与实验\n证件、数据版本、模型、结果',24)
d.line(300,135,300,235,'HTTPS / WSS')
d.line(610,325,690,325,'HTTPS')
d.line(240,415,240,535,'本机SQL连接')
d.line(515,415,735,535,'受控文件访问')
d.text(30,710,940,65,'课程部署可将应用、数据库和文件放在同一开发机。图中为逻辑运行节点，不要求购买多台服务器。',22)
fig(d,'课程原型部署图')
sub('（二）代码组织与运行边界')
table('后端目录与依赖',['目录','职责','允许依赖'],[
['api/routers','参数验证、鉴权、返回DTO','application和schemas'],
['application','用例编排、事务边界、外部协调','domain、repositories接口'],
['domain','状态机、费用和资格规则','标准类型与只读配置'],
['infrastructure','SQLAlchemy仓储、短信地图支付适配器','领域接口和第三方库'],
['algorithms','匈牙利、Dijkstra、ETA封装','不可变输入，不访问订单库'],
['workers','定时扫描、Outbox、支付核实','application'],
['tests与scripts','契约、并发、模拟数据和算法评价','公开业务接口']],[2.8,5.7,4.9])
p('前端按views/auth、views/passenger、views/driver、views/admin划分页面，api存放类型化请求，stores保存当前登录信息和界面状态。数据库结果为订单真值，浏览器缓存不能决定接单或支付成功。')

h('3.2.2  类设计',3)
p('采用BCE对象识别和应用服务分层结合的方式。鲁棒图先定位参与对象，序列图细化调用顺序，设计类图规定属性、操作和依赖。仓储隔离SQLAlchemy，UnitOfWork统一控制提交。图中+代表公开操作，−代表内部属性。')
MODULES=[
('A','公共账户与认证','乘客/司机','注册与登录页',
 ['AuthService','VerificationService'],['UserAccount','AuthSession','SmsChallenge'],
 [('AuthPage',['− phone: str','− role: Role'],['+ register()','+ login()']),
 ('AuthService',['− uow: UnitOfWork','− sms: SmsPort'],['+ register(cmd): AccountDTO','+ login(cmd): SessionDTO']),
 ('AccountRepository',['− session: Session'],['+ getByPhone(): Account?','+ lock(id): Account']),
 ('UserAccount',['− id: int','− role: Role','− status: AccountStatus'],['+ disable(reason)','+ updateProfile(cmd)']),
 ('AuthSession',['− expiresAt: datetime','− revokedAt: datetime?'],['+ isValid(now): bool','+ revoke(now)']),
 ('SmsChallenge',['− expiresAt: datetime','− consumedAt: datetime?'],['+ verify(code,now)','+ consume()'])],
 'UC-A01—06、FR-01—03'),
('P','乘客业务','乘客','叫车与订单页',
 ['PassengerFacade','QuoteService'],['RideOrder','RouteQuote','TripShare'],
 [('PassengerPage',['− locations: Place[]','− currentOrder: OrderDTO?'],['+ requestQuote()','+ submitOrder()']),
 ('PassengerFacade',['− order: OrderService','− quote: QuoteService'],['+ quote(cmd): QuoteDTO','+ export(filter): File']),
 ('ShareService',['− uow: UnitOfWork'],['+ create(orderId): Link','+ revoke(shareId)']),
 ('RideOrder',['− type: OrderType','− appointmentAt: datetime?'],['+ canCancel(): bool','+ checkConflict(interval)']),
 ('RouteQuote',['− route: RouteResult','− eta: EtaResult','− pricingRuleId: int'],['+ isExpired(now): bool','+ total(): Decimal']),
 ('TripShare',['− expiresAt: datetime','− revokedAt: datetime?'],['+ authorize(token,now)','+ revoke(now)'])],
 'UC-P01—10、FR-04—12'),
('D','司机业务','司机','司机工作台',
 ['DriverService','AcceptanceService'],['DriverProfile','Vehicle','RideOrder'],
 [('DriverPage',['− online: bool','− currentTask: OrderDTO?'],['+ accept(orderId)','+ updateTrip(event)']),
 ('DriverService',['− uow: UnitOfWork','− route: RoutingService'],['+ setOnline(cmd)','+ endTrip(cmd): FareDTO']),
 ('AcceptanceService',['− uow: UnitOfWork'],['+ accept(cmd): OrderDTO','+ reject(offerId)']),
 ('DriverProfile',['− busyOrderId: int?','− activeVehicleId: int?'],['+ checkEligibility()','+ occupy(orderId)']),
 ('Vehicle',['− typeId: int','− approvalStatus: ReviewState'],['+ isQualified(): bool','+ disable(reason)']),
 ('RideOrder',['− status: OrderState','− version: int'],['+ accept(driverId)','+ transition(event)'])],
 'UC-D01—09、FR-13—19'),
('M','平台管理','管理员','管理控制台',
 ['ManagementService','ReportService'],['QualificationSubmission','ServiceTicket','PricingRuleVersion'],
 [('AdminPage',['− filters: QueryDTO'],['+ reviewMaterial()','+ resolveTicket()']),
 ('ManagementService',['− uow: UnitOfWork'],['+ review(cmd)','+ publishPricing(cmd)']),
 ('ReportService',['− repository: ReportRepo'],['+ summary(range): ReportDTO','+ export(range): File']),
 ('QualificationSubmission',['− version: int','− status: ReviewState'],['+ approve(reviewer)','+ reject(reason)']),
 ('ServiceTicket',['− type: TicketType','− status: TicketState'],['+ handle(actor,decision)','+ appendEvidence(file)']),
 ('PricingRuleVersion',['− rates: RateSet','− effectiveAt: datetime'],['+ calculate(d,t): Money','+ validateInterval()'])],
 'UC-M01—10、FR-20—27、31、34'),
('O','订单与支付','司乘/支付服务','订单及支付入口',
 ['OrderService','PaymentService'],['RideOrder','PaymentRecord','SettlementEntry'],
 [('OrderRouter',['− auth: CurrentAccount'],['+ create(cmd)','+ advance(id,event)']),
 ('OrderService',['− uow: UnitOfWork','− pricing: PricingService'],['+ create(cmd): OrderDTO','+ cancel(id,reason)']),
 ('PaymentService',['− gateway: PaymentPort','− uow: UnitOfWork'],['+ initiate(id): PaymentDTO','+ confirm(result)']),
 ('RideOrder',['− status: OrderState','− pricingRuleId: int'],['+ endTrip(actual)','+ complete(payment)']),
 ('PaymentRecord',['− amount: Decimal','− status: PaymentState'],['+ markUnknown()','+ confirm(trusted)']),
 ('SettlementEntry',['− amount: Decimal','− type: EntryType'],['+ income(payment)','+ reversal(refund)'])],
 'UC-O01—08、FR-09、18、28—29'),
('I','智能服务','业务调用方','算法与地图入口',
 ['DispatchService','RoutingService / EtaService'],['RoadNetwork','RouteResult','AlgorithmRun'],
 [('ExperimentPage',['− config: ExperimentDTO'],['+ run()','+ inspectMetrics()']),
 ('DispatchService',['− weights: CostConfig','− routing: RoutingService'],['+ match(snapshot): Match[]','+ explain(pair): Cost']),
 ('RoutingService / EtaService',['− graph: RoadGraph','− model: Regressor?'],['+ shortestPath(a,b): Route','+ predict(route,t): Eta']),
 ('RoadNetwork',['− version: str','− adjacency: Edge[][]'],['+ validate(): bool','+ neighbors(node): Edge[]']),
 ('RouteResult / EtaResult',['− edgeIds: int[]','− distanceM: Decimal','− durationS: float?'],['+ toDTO(): RouteDTO','+ provenance(): Version']),
 ('AlgorithmRun',['− datasetVersion: str','− config: JSON'],['+ start()','+ finish(metrics)'])],
 'UC-I01—06、FR-30—34')
]
for code,title,act,bound,ctrl,ents,cs,trace in MODULES:
    sub('（'+code+'）'+title+'子系统')
    p('职责及追踪范围为'+trace+'。')
    links=[(0,1,'调用'),(1,2,'依赖'),(1,3,'协调'),(1,4,'操作'),(2,5,'访问')]
    if code=='A':links=[(0,1,'调用'),(1,2,'依赖'),(1,3,'协调'),(1,4,'管理'),(1,5,'消费')]
    if code=='M':links=[(0,1,'管理'),(0,2,'报表'),(1,3,'审核'),(1,4,'处置'),(1,5,'发布')]
    if code=='O':links=[(0,1,'命令'),(0,2,'支付'),(1,3,'状态'),(2,4,'核实'),(2,5,'入账')]
    fig(classes('设计类图-'+code,cs,links),title+'设计类图',
        '图仅展示关键属性与操作，完整字段见3.3，公开契约见3.5。重复出现的RideOrder表示同一个领域类。')
    fig(robust('鲁棒图-'+code,act,bound,ctrl,ents),title+'关键对象鲁棒图',
        '参与者经边界对象发起请求，由控制对象协调实体。服务端再次验证身份、状态和数据归属。')

sub('（三）核心用例的序列设计')
SEQUENCES=[
('注册验证码','DS-AUTH','FR-01—03、UC-A01—06、BR-01、AC-01',
 ['用户','AuthPage\n边界','AuthService\n控制','SmsPort\n适配器','AccountRepo\n仓储'],
 [(0,1,'提交手机号及验证码'),(1,2,'register(cmd,key)'),(2,3,'验证用途、有效期及一次使用'),(3,2,'返回校验结果',True),(2,4,'事务内消费挑战并创建账户'),(4,2,'唯一手机号或冲突',True),(2,1,'返回账户，不返回材料秘密',True),(1,0,'成功或字段级错误',True)],
 '验证码挑战和账户写入统一提交。手机号冲突、过期或已用均终止注册。'),
('报价建单','DS-CREATE','FR-04—06、UC-P01—03、UC-O01、BR-03—04、09、13—14',
 ['乘客','PassengerPage','QuoteService','OrderService','UnitOfWork'],
 [(0,1,'选点、车型、时间和优惠'),(1,2,'quote(request)'),(2,1,'自主路线、分段ETA与费用',True),(0,1,'确认报价'),(1,3,'create(quote_id,key)'),(3,4,'锁账户，复核冲突、报价和名额'),(4,3,'保存订单、优惠预留、日志和事件',True),(3,1,'返回同一订单或报价变化',True)],
 '报价初值有效期2分钟，确认时按服务端规则复核。变化需重新确认，未确认不建单。'),
('预约与改派','DS-SCHEDULE','FR-16、29、UC-O02、07、BR-03、06、AC-03、05',
 ['调度Worker','OrderService','DispatchService','数据库','司机页面'],
 [(0,1,'每2秒扫描到期预约'),(1,3,'条件推进到待派单并记日志'),(1,2,'match(snapshot)'),(2,1,'返回候选及成本版本',True),(1,3,'复核并建立30秒指派'),(1,4,'发布指派通知'),(0,1,'扫描应答及最终接单期限'),(1,3,'过期失效，改派或取消'),(1,4,'通知最新状态')],
 '重启后按持久时间重判。单轮拒绝记录保留，最终超时优先于新一轮指派。'),
('并发接单','DS-ACCEPT','FR-15—16、UC-D03—04、BR-05—07、NFR-09、AC-04',
 ['司机','DriverPage','AcceptanceService','DriverRepo','OrderRepo'],
 [(0,1,'抢单或接受有效指派'),(1,2,'accept(order_id,offer_id,key)'),(2,3,'锁司机，验证车辆与时间占用'),(2,4,'锁订单，复核状态及指派归属'),(2,4,'条件更新绑定司机与版本'),(2,3,'写入busy_order_id，清理指派'),(2,4,'追加日志及Outbox，同事务提交'),(2,1,'成功或409并返回最新状态',True)],
 '锁顺序和重试见3.7。两个司机争抢时仅一次订单更新生效，同司机争抢两单由档案锁串行化。'),
('取消订单','DS-CANCEL','FR-08、28、UC-P05、UC-O03、BR-08、14、AC-04、16',
 ['乘客','OrderPage','OrderService','UnitOfWork','Outbox'],
 [(0,1,'确认取消并填写原因'),(1,2,'cancel(id,version,key)'),(2,3,'锁相关司机和订单'),(3,2,'返回当前状态及占用',True),(2,3,'仅开始前取消，释放司机与优惠'),(2,3,'写状态日志和通知事件并提交'),(2,4,'请求发送事件'),(2,1,'返回取消结果或状态冲突',True)],
 '若接单先提交，取消按已接单且未开始的最新状态判断。若行程已开始则拒绝直接取消并引导异常工单。'),
('结束计费','DS-FARE','FR-09、17—18、UC-D07、UC-I04、BR-09、13—14、AC-15',
 ['司机','DriverPage','OrderService','PricingService','UnitOfWork'],
 [(0,1,'结束载客行程'),(1,2,'end_trip(order_id,key)'),(2,4,'锁订单并校验载客观测'),(4,2,'实际米数与业务秒数',True),(2,3,'calculate(actual,locked_versions)'),(3,2,'账单、优惠门槛及预估差额',True),(2,4,'保存应付，释放司机，必要时释放优惠'),(2,4,'待支付与日志同事务提交'),(2,1,'显示明细，重复请求返回原账单',True)],
 '观测缺失或异常时保留行程中并建立异常工单，不用预测值冒充实际里程或时间。'),
('支付结算','DS-PAY','FR-09、18、26、UC-P06、UC-O04—05、BR-10、14、AC-06、16',
 ['乘客页面','PaymentService','PaymentPort','UnitOfWork','通知Worker'],
 [(0,1,'支付已冻结的应付金额'),(1,3,'创建唯一在途支付并提交'),(1,2,'initiate(trade,key)'),(2,1,'结果或处理中',True),(2,1,'可信通知或主动查询结果'),(1,2,'核验来源、交易、金额及状态'),(1,3,'锁订单，去重并确认支付'),(1,3,'完成订单、核销优惠、结算和日志'),(1,4,'提交后发送事件'),(1,0,'返回权威结果，未知时继续查询',True)],
 '外部调用不占用数据库事务。支付状态未知不新建另一次扣款。重复成功通知返回原确认结果。'),
('资质审核','DS-REVIEW','FR-13、20—22、UC-M02、BR-05、12、AC-07',
 ['管理员','ReviewPage','ManagementService','UnitOfWork','司机页面'],
 [(0,1,'查阅受控材料'),(1,2,'review(submission,version,decision)'),(2,3,'锁账户、司机与材料版本'),(3,2,'当前状态及审核对象',True),(2,3,'写审核结论、资格和审计'),(2,3,'停用时阻止新接单并生成处置事件'),(2,4,'通知结果及退回理由'),(2,1,'返回审核版本或冲突',True)],
 '审核界面读取私有文件需要授权。旧版本被替代或已审核时返回冲突，不覆盖历史。'),
('路径与预测','DS-ROUTE','FR-30、32—34、UC-I01—04、BR-15、AC-10—11、14',
 ['业务调用方','RoutingService','Dijkstra','EtaService','PricingService'],
 [(0,1,'起终点、车型、出发时刻'),(1,2,'校验节点后求最短距离'),(2,1,'路段序列及距离或不可达',True),(1,3,'predict(route,departure)'),(3,1,'模型或历史速度预测及版本',True),(1,4,'送达段费用试算'),(4,0,'分段时间、预计时刻及费用明细',True)],
 '接驾段不计入乘客费用。高德参考耗时另作参考值，自主路线和预测均保留来源。')
]
for name,id,trace,parts,msgs,note in SEQUENCES:
    design(id,name,trace,note)
    fig(seq('序列图-'+name,parts,msgs,note),name+'序列图')

sub('（四）通信图与状态机')
d=Diagram('接单通信图',1000,600)
for x,y,w,hh,t in [(20,20,260,110,'driverPage\n«boundary»'),(375,20,250,110,'acceptance\n«control»'),(725,20,250,110,'orderRepo\n«repository»'),(170,370,270,115,'driverProfile\n«entity»'),(600,370,300,115,'statusLog / outbox\n«entity»')]:d.rect(x,y,w,hh,t,22)
for a in [(280,75,375,75,'1 accept'),(625,75,725,75,'1.2 锁订单'),(440,130,300,370,'1.1 锁司机并校验'),(730,130,440,400,'1.3 更新占用'),(500,130,735,370,'1.4 追加日志和事件')]:d.line(*a,size=20)
d.text(20,520,960,60,'1.5 同事务提交后响应。消息编号说明控制对象内部的调用次序。',22)
fig(d,'唯一接单对象通信图')
d=Diagram('支付通信图',1000,590)
for x,y,t in [(20,25,'paymentPage\n«boundary»'),(375,25,'paymentService\n«control»'),(725,25,'paymentPort\n«boundary»'),(20,360,'paymentRecord\n«entity»'),(375,360,'rideOrder / hold\n«entity»'),(725,360,'settlement / log\n«entity»')]:d.rect(x,y,250,120,t,22)
for a in [(270,85,375,85,'1 initiate'),(625,85,725,85,'2 调渠道'),(730,145,520,360,'3 核实后确认'),(375,420,270,420,'3.1 支付去重'),(625,420,725,420,'3.3 结算与日志')]:d.line(*a,size=20)
d.text(20,515,950,60,'3.2 核销优惠并完成订单。3.1—3.3处于同一个本地事务。',22)
fig(d,'支付确认对象通信图')
d=Diagram('订单状态图',1000,830)
states=[(15,35,'预约待触发\nSCHEDULED'),(355,35,'待派单\nDISPATCHING'),(695,35,'待接单\nOFFERED'),
(695,270,'待接驾\nACCEPTED'),(355,270,'已到达\nARRIVED'),(15,270,'行程中\nIN_TRIP'),
(15,510,'待支付\nWAIT_PAYMENT'),(355,510,'已完成\nCOMPLETED'),(695,510,'已取消\nCANCELLED')]
for x,y,t in states:d.rect(x,y,285,105,t,22,kind='state')
for a in [(300,88,355,88,'到期'),(640,88,695,88,'指派'),(835,140,835,270,'司机接受'),(695,320,640,320,'到达'),(355,320,300,320,'开始'),(157,375,157,510,'结束'),(300,562,355,562,'支付成功'),(640,375,835,510,'开始前取消')]:d.line(*a,size=18)
d.text(30,675,940,120,'即时单从DISPATCHING开始。抢单可从DISPATCHING直接到ACCEPTED。\n拒单或30秒超时从OFFERED回DISPATCHING。\nSCHEDULED、DISPATCHING、OFFERED、ACCEPTED、ARRIVED可按规则取消。',22)
fig(d,'订单状态图','行程开始后的异常终止由工单审核后冻结实际账单，进入WAIT_PAYMENT，最终支付完成。未核实收费和异常处理完成前不得直接设为COMPLETED。')
table('状态迁移及守卫条件',['原状态','事件与条件','目标状态'],[
['SCHEDULED','到达预约前15分钟且未取消','DISPATCHING'],
['DISPATCHING','发出有效指派，未过最终期限','OFFERED'],
['DISPATCHING/OFFERED','合格司机抢单或被指派司机应答成功','ACCEPTED'],
['OFFERED','拒单或30秒到期，尚未最终超时','DISPATCHING'],
['ACCEPTED','司机到达上车点','ARRIVED'],
['ARRIVED','确认乘客上车且时刻合理','IN_TRIP'],
['IN_TRIP','正常结束或工单批准终止，实际观测有效','WAIT_PAYMENT'],
['WAIT_PAYMENT','服务端确认唯一成功支付或零元确认','COMPLETED'],
['开始前各状态','授权取消或无人接单达到最终期限','CANCELLED']],[3.3,7.3,2.8])
p('评价独立保存，不新增“已评价”订单状态。支付记录有自己的生命周期。终态COMPLETED和CANCELLED不能回退，日志跟随每次合法迁移追加。')
d=Diagram('司机工作状态',1000,540)
for x,y,t in [(20,35,'未出车'),(370,35,'已出车空闲'),(720,35,'指派待应答'),(370,335,'已接单履约')]:d.rect(x,y,250,100,t,23,kind='state')
for a in [(270,85,370,85,'出车'),(620,85,720,85,'指派'),(845,135,620,335,'接受'),(495,135,495,335,'抢单')]:d.line(*a,size=20)
d.line(380,335,380,135,'结束/开始前取消',size=19)
d.text(30,465,940,60,'拒单回空闲，收车后禁止新接单。履约中的收车不强制终止任务。',21)
fig(d,'司机工作状态图','工作状态是online、busy_order_id和pending_offer_id的组合投影。资格不符不能出车，接驾和载客都占用司机。')
d=Diagram('支付状态',1000,670)
for x,y,t in [(20,35,'CREATED'),(370,35,'PROCESSING'),(720,35,'UNKNOWN'),(200,360,'SUCCEEDED'),(650,360,'FAILED')]:d.rect(x,y,250,100,t,23,kind='state')
for a in [(270,85,370,85,'调用渠道'),(620,85,720,85,'结果不明'),(495,135,325,360,'确认成功'),(530,135,775,360,''),(800,135,420,360,''),(845,135,845,360,'查询失败')]:d.line(*a,size=19)
d.rect(620,280,150,42,'确认失败',20,kind='text',fill='white')
d.rect(600,165,150,42,'查询成功',20,kind='text',fill='white')
d.text(30,535,940,90,'成功记录不可被迟到失败覆盖。\n仅确定FAILED后才允许以新请求键发起下一次支付。',22)
fig(d,'支付状态图','UNKNOWN不是扣款失败。按原请求键查询或通过可信通知恢复，不能立即生成第二笔扣款。')
d=Diagram('资质审核状态',1000,600)
for x,y,t in [(20,35,'待提交'),(375,35,'PENDING'),(725,35,'APPROVED'),(375,340,'REJECTED')]:d.rect(x,y,245,100,t,23,kind='state')
for a in [(265,85,375,85,'提交'),(620,85,725,85,'通过'),(495,135,495,340,'退回并说明'),(385,340,385,135,'新版本重提')]:d.line(*a,size=19)
d.text(20,490,960,80,'已通过资料被撤销或失效后，阻止新出车接单。\n旧审核版本保留，重提追加新版本。',22)
fig(d,'资质审核状态图','已执行的行程转异常处置，审核结论和材料历史不覆盖。')

h('3.2.3  类说明',3)
p('属性的持久化类型以3.3为准，方法签名以本节和3.5的DTO契约为准。服务对象不保存跨请求的可变订单状态。仓储方法接收同一UnitOfWork中的数据库会话，不自行提前提交。')
CLASS_DETAILS=[
['UserAccount','id、phone、role、status、session_version','disable(reason)、verifyOwnership(actor)','账户启停后撤销会话，唯一手机号'],
['AuthService','account_repo、session_repo、sms_port','register(cmd)、login(cmd)、logout(session)','会话有效期和版本双校验'],
['VerificationService','challenge_repo、sms_port','send(phone,purpose)、consume(code)','60秒间隔、5分钟有效、一次使用'],
['PassengerFacade','quote_service、order_service','quote(cmd)、history(filter)、export(filter)','只访问本人订单，不重复保存状态'],
['ShareService','share_repo、clock','create(order)、revoke(id)、resolve(token)','默认24小时，返回脱敏投影'],
['DriverProfile','active_vehicle_id、busy_order_id、pending_offer_id','checkEligibility()、occupy(id)、release(id)','同司机接单串行化'],
['DriverService','driver_repo、trip_repo、uow','setOnline(cmd)、arrive(id)、start(id)、endTrip(cmd)','时间、里程来源可追踪'],
['AcceptanceService','driver_repo、order_repo、uow','accept(cmd)、reject(offer_id)','抢单与指派共用一个入口'],
['ManagementService','qualification_repo、ticket_repo、audit_repo','review(cmd)、publishPricing(cmd)、resolve(cmd)','状态版本检查和敏感动作留痕'],
['ReportService','report_repo','summary(range)、income(driver,range)','统一口径，零分母不计算比例'],
['RideOrder','status、version、pricing_rule_id、quote_id','transition(event)、cancel(reason)、freezeFare(actual)','开始前取消，终态不可回退'],
['OrderService','uow、pricing_service、dispatch_port','create(cmd)、cancel(cmd)、advance(cmd)','负责事务、日志和Outbox'],
['SchedulerService','clock、order_service、payment_service','scanDue(now)、expireOffers(now)、reconcile()','条件更新幂等，重启可恢复'],
['PricingService','rule_repo、promotion_repo','quote(d,t,rules)、settle(actual,locked)','Decimal计算，接驾不计费'],
['PaymentService','payment_port、uow','initiate(order)、confirm(trusted)、queryPending()','金额和订单核实，未知结果不得重扣'],
['PaymentRecord','provider、amount、status、provider_trade_no','confirm(result)、markUnknown()','每单一个在途或成功记录'],
['SettlementEntry','order_id、driver_id、amount、entry_type','income(payment)、reversal(refund)','原流水追加，零元也可追踪'],
['DispatchService','routing_service、eta_service、cost_config','match(snapshot)、explain(pair)','无可行边不强配，提交另验'],
['RoutingService','road_graph、network_version','shortestPath(a,b)、treeFrom(source)','同源复用Dijkstra结果'],
['EtaService','feature_builder、rf_model、history_stats','predict(route,departure)、fallback(route)','只用已知特征，标记方法与版本'],
['ExperimentService','dataset_store、algorithm_registry','runDispatch(config)、evaluateEta(config)','独立测试，种子与原始结果持久化'],
['UnitOfWork','session、repositories','begin()、commit()、rollback()','本地原子提交，异常统一回滚'],
['Repository<T>','session','get(id)、lock(id)、save(entity)','仅存取，不编写跨模块业务流程'],
['SmsPort / PaymentPort / MapPort','mode、timeout、provider_config','send/verify、initiate/query、search/route','测试与真实实现同契约'],
['OutboxPublisher','outbox_repo、socket_hub','publishBatch()、retry(event)','至少一次通知，客户端去重'],
['RouteResult / EtaResult','edge_ids、distance_m、duration_s、method','validate()、toDTO()','值对象不单独承担订单状态'],
['页面边界类','请求DTO、展示DTO、loading、error','submit()、refresh()、render()','原型在3.6，不直接访问数据库']
]
table('主要软件类说明',['类名','关键属性','公开操作','约束'],CLASS_DETAILS,[3.0,3.8,3.7,2.9])
p('Vehicle、QualificationSubmission、EmergencyContact、PricingRuleVersion、Promotion及其版本、Review、ServiceTicket、TripShare、AlgorithmRun等实体的完整属性见3.3。其业务操作只能通过对应应用服务调用，证据文件、日志和版本记录采用追加方式。')

