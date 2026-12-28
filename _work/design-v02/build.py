from pathlib import Path
from copy import deepcopy
from zipfile import ZipFile,ZIP_DEFLATED
from hashlib import sha256
from docx import Document
from docx.shared import Cm,Pt
from docx.text.paragraph import Paragraph
from docx.oxml.ns import qn
import sys,re,json,io,datetime
WORK=Path(__file__).parent
OLD=WORK.parent/'design-v01'
sys.path.insert(0,str(OLD))
# 原版数据库设计数据沿用，避免删减业务事实。
from schema import TABLES
sys.path.remove(str(OLD))
from diagrams import CASES,robustness,sequence,Diagram,grid,PAGES,save_drawio
import figures
# 只复用原稿页面、段落和表格构建器。
source=(OLD/'build_design.py').read_text('utf8').split('# 封面沿用指导书排版。')[0]
source=source.replace('from schema import TABLES, BY_NAME','from schema import BY_NAME')
source=source.replace('from figures import Diagram,grid,seq,robust,classes,save_drawio,PAGES','')
exec(compile(source,str(OLD/'build_design.py'),'exec'))
WORK=Path(__file__).parent
FINAL=OUT/'网约车预约管理系统_设计规格说明书_V0.2.docx'
# 输出目录、图元全部归入新版。
figures.WORK=WORK
figures.IMAGES=WORK/'images'
figures.IMAGES.mkdir(exist_ok=True)
BASIC_TABLE=table
def table(title,headers,rows,widths=None):
    t=BASIC_TABLE(title,headers,rows,widths)
    for row in t.rows:
        for c in row.cells:
            for pp in c.paragraphs:
                pp.paragraph_format.line_spacing=1.0
    return t
def figure(d,title):
    path=d.save()
    a=para('',center=True)
    a.paragraph_format.first_line_indent=Cm(0)
    a.paragraph_format.space_after=Pt(0)
    a.paragraph_format.space_before=Pt(2)
    a.paragraph_format.keep_with_next=True
    width=min(13.4,14*d.w/d.h)
    a.add_run().add_picture(str(path),width=Cm(width))
    counts['figure']+=1
    cap=f'图3-{counts["figure"]}  {title}'
    caption=para(cap,'caption')
    if d.name.startswith('序列图-'):caption.paragraph_format.keep_with_next=True
    FIGS.append({'name':d.name,'caption':cap,'module':current_module})
current_module=''
# 沿用原稿封面与段落格式，更新版本。
previous=Document(OUT/'网约车预约管理系统_设计规格说明书_V0.1.docx')
for e in list(previous.element.body):
    text=''.join(t.text or '' for t in e.iter(qn('w:t')))
    if text=='设计内容导读':break
    if e.tag==qn('w:sectPr'):continue
    new=deepcopy(e)
    if text.startswith('版本'):
        ts=list(new.iter(qn('w:t')));ts[0].text='版本 V0.2  精简修订稿'
        for t in ts[1:]:t.text=''
    body.insert(len(body)-1,new)
h('3  设计规格说明书',1,page=True)
p('本说明书依据V0.5需求和实验指导书第3章编写。系统采用B/S前后端分离架构，按账户、乘客、司机、平台、订单支付和智能服务六个子系统设计。重要用例用鲁棒图和序列图说明，字段与约束集中列入数据库设计。')
h('3.1  引言')
h('3.1.1  命名规则',3)
table('命名与数据约定',['对象','规则及示例'],[
['代码','Python方法/模块snake_case，类PascalCase，常量大写；Vue组件PascalCase。'],
['数据库','小写单数表名及snake_case字段，主键id，外键以_id结尾；索引采用uq_、idx_前缀。'],
['接口','/api/v1加资源名，金额为十进制字符串，ID以字符串传输。'],
['单位','库内UTC，界面Asia/Shanghai；内部米、秒，界面公里、分钟；坐标系显式标记。']],[2.0,11.4])
h('3.1.2  术语定义',3)
table('主要术语',['术语','含义'],[
['BCE','边界对象接收交互，控制对象编排用例，实体对象保存业务事实。'],
['ETA','分段预计时长及预计到达时刻。'],
['幂等','同一请求重复执行不重复建单、收费或结算。'],
['加权匈牙利','以距离、ETA、评分和负载构造成本矩阵，再进行一对一批量匹配。'],
['Dijkstra / 随机森林','分别用于独立路网最短距离路径规划和行程时长预测。']],[3.1,10.3])
h('3.1.3  相关文档',3)
p('业务依据为《网约车预约管理系统需求规格说明书V0.5》，格式依据为2026秋实验指导书附录第3章。参考taren.docx的架构对比、重要用例BCE设计及数据库表格写法。规则或接口变更同步更新需求、设计与测试用例。')

h('3.2  系统设计',page=True)
h('3.2.1  体系结构设计',3)
table('架构方案对比',['考量','模块化单体','微服务'],[
['一致性','接单、优惠、支付采用本地事务','跨服务协调和补偿复杂'],
['部署与分工','一套后端、同一数据库，模块接口分工','服务独立部署，运维工作较多'],
['性能与扩展','进程内调用，适合课程规模','独立扩容便利，网络成本更高'],
['安全及环境','集中鉴权与隐私控制，适配4核16GB开发机','服务间认证和数据边界更复杂'],
['选择','采用，适合四人及课程时限','保留为后续扩展方案']],[2.1,5.65,5.65])
p('前端采用Vue 3、TypeScript、Element Plus和ECharts，后端FastAPI，数据库MySQL 8.4，SQLAlchemy管理访问，Alembic管理迁移。高德提供地图、地点检索及导航参考，智能派单、Dijkstra和ETA模型由小组实现。短信和支付保留真实接口，开发阶段使用同契约测试适配器。')
d=grid('逻辑包图',[
'SS-A 账户认证','SS-P 乘客业务','SS-D 司机业务',
'SS-M 平台管理','SS-O 订单与支付','SS-I 智能服务'],
[(1,0,'认证'),(1,4,'下单'),(2,4,'接单履约'),(3,4,'管理处置'),(4,5,'派单/路线/ETA')],cellh=105)
figure(d,'系统逻辑架构包图')
p('SS-O统一维护订单、计价、支付和日志。角色子系统调用公共服务，SS-I只返回算法建议，由订单服务复核并提交。')
d=grid('组件图',[
'Web前端\n页面、地图组件','FastAPI\n业务接口与WebSocket','算法组件\n匈牙利/Dijkstra/RF',
'调度Worker\n预约、超时、核实','数据组件\nMySQL及私有文件','外部适配器\n高德、短信、支付'],
[(0,1,'HTTPS'),(1,2,'计算'),(1,4,'事务'),(3,4,'扫描'),(1,5,'接口')],cellh=110)
figure(d,'系统组件图')
d=Diagram('部署图',1000,620)
for x,y,w,hh,s in [(30,25,940,90,'用户浏览器  /  Vue前端与高德JS API'),
(30,230,580,150,'应用节点\nFastAPI＋调度Worker＋只读算法模型'),
(700,230,270,150,'第三方服务\n高德/短信/支付'),
(30,500,440,100,'MySQL 8.4'),
(555,500,415,100,'私有材料、路网、模型和结果')]:d.rect(x,y,w,hh,s,size=25)
for a in [(320,115,320,230,'HTTPS/WSS'),(610,305,700,305,'HTTPS'),(270,380,270,500,'SQL'),(550,380,760,500,'受控文件')]:d.line(*a,size=20)
figure(d,'课程原型部署图')
p('应用、数据库和文件可部署于同一开发机，API与Worker分进程运行。后端按路由、应用服务、领域对象、仓储和外部适配器分层，禁止浏览器直接访问数据库。')

h('3.2.2  类设计与重要用例实现',3)
p('下列8个重要用例覆盖跨模块协作、并发或外部服务风险。每个用例配套鲁棒图与序列图，其余查询、资料维护和列表操作复用相同控制对象，不逐一绘图。鲁棒图中的图符依次表示参与者、边界、控制和实体。')
table('关键设计对象清单',['子系统','边界对象','控制对象','主要实体'],[
['账户认证','注册/登录页面','注册控制器','用户、会话、验证码'],
['乘客业务','叫车/订单页面','下单控制器','报价、订单、优惠占用'],
['司机业务','司机工作台','接单控制器','司机、车辆、指派、订单'],
['平台管理','审核/管理页面','审核控制器','资质、工单、规则、审计'],
['订单支付','行程/支付页面、支付服务','结算/支付控制器','观测、账单、支付、流水'],
['智能服务','派单/路线调用接口','派单/路线预测控制器','路网、模型、算法记录']],[2.2,3.0,3.1,5.1])
modules=[
('SS-A','（一）公共账户与认证子系统','负责注册、登录、会话、实名和联系人，服务端统一校验角色与数据归属。'),
('SS-P','（二）乘客业务子系统','负责选点、报价、即时与预约叫车、订单跟踪、分享、评价和导出。'),
('SS-D','（三）司机业务子系统','负责资质提交、出收车、接拒单、接驾送达和收入查询。'),
('SS-M','（四）平台管理子系统','负责资格审核、账户车辆、异常工单、计价优惠和运营统计。'),
('SS-O','（五）订单与支付子系统','统一控制订单状态、预约触发、费用、支付、优惠核销及结算日志。'),
('SS-I','（六）智能服务子系统','提供批量派单、路径、ETA与实验能力，算法结果不能绕过订单约束。')]
for code,title,desc in modules:
    current_module=code
    q=sub(title)
    p(desc)
    for case_index,case in enumerate([x for x in CASES if x['module']==code]):
        q=sub(case['title']+'（'+case['id']+'）')
        p(case['description'])
        figure(robustness(case),case['title']+'鲁棒图')
        figure(sequence(case),case['title']+'序列图')
        p(case['exception'])
    if code=='SS-O':
        sub('订单状态约束')
        d=Diagram('订单状态图',1000,690)
        states=[(15,20,'预约待触发'),(355,20,'待派单'),(695,20,'待接单'),
                (695,225,'待接驾'),(355,225,'已到达'),(15,225,'行程中'),
                (15,440,'待支付'),(355,440,'已完成'),(695,440,'已取消')]
        for x,y,s in states:d.rect(x,y,280,85,s,size=26,kind='state')
        for a in [(295,62,355,62,'到期'),(635,62,695,62,'指派'),(835,105,835,225,'接单'),
                  (695,265,635,265,'到达'),(355,265,295,265,'上车'),
                  (155,310,155,440,'结束'),(295,482,355,482,'支付'),
                  (635,310,835,440,'开始前取消')]:d.line(*a,size=19)
        d.text(20,570,960,95,'即时单从待派单开始，抢单可直接进入待接驾。\n拒单或应答超时返回待派单，评价独立保存。',23)
        figure(d,'订单状态图')
        p('指派应答30秒，即时单创建5分钟仍无人接单自动取消，预约单出发后10分钟仍无人接单自动取消。开始前允许取消，开始后的异常终止走工单并保留实际记录，已完成和已取消不能回退。')
current_module=''
h('3.2.3  类说明',3)
p('实体属性及类型见3.3，本节仅列重要控制对象操作。边界对象负责输入输出，业务控制对象执行校验、事务和对象协作。')
table('核心控制类说明',['控制对象','关键操作','协作与约束'],[
['注册控制器','register、login、logout','用户/会话/验证码，唯一手机号及退出失效'],
['下单控制器','quote、create、cancel','路线报价/订单/优惠，校验时间与重复请求'],
['接单控制器','accept、reject','司机/订单/指派，同司机和同订单唯一占用'],
['审核控制器','review、resolve','材料/司机/工单/审计，按版本处理'],
['结算控制器','end_trip、calculate','载客观测/计价版本/优惠，Decimal计算'],
['支付控制器','initiate、confirm、query','支付服务/订单/流水，可信核实和幂等'],
['派单控制器','match、explain','订单司机快照，加权成本及匈牙利'],
['路线预测控制器','shortest_path、predict','有向路网/模型，分段路线和ETA']],[2.8,4.0,6.6])

