"""V0.2: preserve the original requirements while expanding subsystem use cases."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from lxml import etree
import math

WORK=Path(__file__).resolve().parent
ROOT=WORK.parents[1]
DRAWIO=ROOT/'outputs'/'网约车系统_子系统与详细用例图.drawio'
FONT=r'C:\Windows\Fonts\simsun.ttc'
BFONT=r'C:\Windows\Fonts\simhei.ttf'

# 每条用例记录编号、名称、外部参与者、原需求追踪，不增加原范围之外的业务。
SPECS=[
('A','公共账户与认证','统一身份入口、会话、个人资料和实名资料；管理员账户由平台预置。',[
('01','注册账户','乘客／司机','FR-01'),('02','登录系统','三类角色','FR-02'),('03','退出登录','三类角色','FR-02'),('04','维护个人资料','三类角色','FR-02—03'),('05','提交实名信息','乘客','FR-03'),('06','校验手机验证码','乘客／司机、短信服务','FR-01')]),
('P','乘客业务','面向乘客提供叫车、预约、行程查询、支付入口和乘车服务；订单事实由公共订单能力维护。',[
('01','选择地点与车型','乘客','FR-04'),('02','发起即时叫车','乘客','FR-05'),('03','预约未来用车','乘客','FR-06'),('04','跟踪订单进度','乘客','FR-07'),('05','取消未开始行程','乘客','FR-08'),('06','支付行程费用','乘客、支付服务','FR-09'),('07','评价已完成行程','乘客','FR-11'),('08','查询并导出行程','乘客','FR-12'),('09','分享或撤销行程','乘客','FR-10'),('10','维护紧急联系人','乘客','FR-03')]),
('D','司机业务','面向司机提供资质提交、出收车、听单接单、行程执行、收入和评价服务。',[
('01','提交资质和车辆','司机','FR-13'),('02','出车或收车','司机','FR-14'),('03','查看听单大厅并抢单','司机','FR-15'),('04','接受或拒绝指派','司机','FR-16'),('05','查看路线并确认到达','司机','FR-17'),('06','开始行程','司机','FR-17'),('07','结束行程','司机','FR-17'),('08','查询收入和流水','司机','FR-18'),('09','查看评价并申诉','司机','FR-19')]),
('M','平台管理','面向管理员提供信息维护、资质审核、异常处置、规则配置和报表；管理动作保留审计记录。',[
('01','管理乘客与司机','管理员','FR-20'),('02','审核司机资质','管理员','FR-21'),('03','管理车辆与车型','管理员','FR-22'),('04','监控订单和日志','管理员','FR-23'),('05','处理超时与爽约','管理员','FR-24'),('06','处理投诉与申诉','管理员','FR-24'),('07','配置计价规则','管理员','FR-25'),('08','配置优惠活动','管理员','FR-26'),('09','查询运营报表','管理员','FR-27'),('10','查看算法实验报告','管理员','FR-31、34')]),
('O','订单与支付','统一维护预约触发、订单状态、唯一接单、支付核实、结算和日志；其他子系统通过该能力改变订单。',[
('01','创建并校验订单','乘客业务','FR-05—06'),('02','执行指派与改派','司机业务、调度任务','FR-15—16、30'),('03','推进或取消订单','司乘业务、平台管理','FR-08、17、28'),('04','确认支付结果','支付服务','FR-09'),('05','生成结算与流水','支付服务（成功通知）','FR-18'),('06','查询状态轨迹','司乘业务、平台管理','FR-07、23、28'),('07','触发预约与超时','调度任务','FR-29'),('08','记录状态变更日志','由订单状态用例包含','FR-28')]),
('I','智能服务','提供派单匹配、路线与ETA能力，以及管理员可复现的算法评估；算法建议由订单能力校验后生效。',[
('01','匹配订单与司机','订单与支付','FR-30'),('02','规划接驾路线','司机业务','FR-32'),('03','规划送达路线','司乘业务','FR-32'),('04','预测时长与预估费','司乘业务','FR-33'),('05','运行派单对比实验','管理员','FR-31'),('06','评估ETA预测误差','管理员','FR-34')]),
]

def ft(sz=25,b=False):return ImageFont.truetype(BFONT if b else FONT,sz)
def text(d,xy,s,sz=25,b=False):d.multiline_text(xy,s,font=ft(sz,b),fill='black',anchor='mm',align='center',spacing=6)
def line(d,a,b,dash=False,head=False):
    if dash:
        dist=math.dist(a,b)
        for k in range(0,int(dist),16):
            end=min(k+9,dist);d.line([(a[0]+(b[0]-a[0])*k/dist,a[1]+(b[1]-a[1])*k/dist),(a[0]+(b[0]-a[0])*end/dist,a[1]+(b[1]-a[1])*end/dist)],fill='black',width=2)
    else:d.line([a,b],fill='black',width=2)
    if head:
        ang=math.atan2(b[1]-a[1],b[0]-a[0]);s=12
        d.line([(b[0]-s*math.cos(ang-.45),b[1]-s*math.sin(ang-.45)),b,(b[0]-s*math.cos(ang+.45),b[1]-s*math.sin(ang+.45))],fill='black',width=2)

mx=etree.Element('mxfile',host='app.diagrams.net',version='24.7.17')
def new_page(name,w,h):
    diagram=etree.SubElement(mx,'diagram',id='page'+str(len(mx)+1),name=name)
    model=etree.SubElement(diagram,'mxGraphModel',dx='1200',dy='900',grid='1',gridSize='10',page='1',pageScale='1',pageWidth=str(w),pageHeight=str(h),math='0',shadow='0')
    root=etree.SubElement(model,'root');etree.SubElement(root,'mxCell',id='0');etree.SubElement(root,'mxCell',id='1',parent='0')
    return root
def cell(root,id,label,x,y,w,h,style='rounded=0;whiteSpace=wrap;html=0;fontFamily=SimSun;fontSize=24;fillColor=#ffffff;strokeColor=#000000;'):
    c=etree.SubElement(root,'mxCell',id=id,value=label,style=style,vertex='1',parent='1');etree.SubElement(c,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),**{'as':'geometry'});return c
def edge(root,id,src,dst,include=False):
    style='endArrow=open;endFill=0;dashed=1;html=0;fontSize=20;labelBackgroundColor=#ffffff;' if include else 'endArrow=none;html=0;'
    c=etree.SubElement(root,'mxCell',id=id,value='«include»' if include else '',style=style,edge='1',parent='1',source=src,target=dst);etree.SubElement(c,'mxGeometry',relative='1',**{'as':'geometry'});return c

def waypoints(c,points):
    arr=etree.SubElement(c.find('mxGeometry'),'Array',**{'as':'points'})
    for x,y in points:etree.SubElement(arr,'mxPoint',x=str(x),y=str(y))

def actor(d,x,y,label):
    d.ellipse((x-15,y-45,x+15,y-15),outline='black',width=3)
    for a,b in [((x,y-15),(x,y+30)),((x-30,y),(x+30,y)),((x,y+30),(x-24,y+63)),((x,y+30),(x+24,y+63))]:line(d,a,b)
    text(d,(x,y+96),label,28,True)

def diagram(code,title,items,labels=None,relations=None):
    height=150+len(items)*105
    im=Image.new('RGB',(1100,height),'white');d=ImageDraw.Draw(im)
    d.rectangle((180,20,920,height-30),outline='black',width=3)
    text(d,(550,57),title+'子系统',31,True)
    root=new_page(title+'用例图',1100,height)
    cell(root,'boundary',title+'子系统',180,20,740,height-50,'swimlane;startSize=65;horizontal=1;whiteSpace=wrap;html=0;fontFamily=SimHei;fontSize=28;fillColor=#ffffff;strokeColor=#000000;')
    pts={};nodes=[]
    for k,(n,name,who,fr) in enumerate(items):
        x=550;y=130+k*105
        pts[n]=(x,y);nodes.append((n,name,x,y))
        cell(root,code+n,'UC-'+code+n+'  '+name,x-290,y-38,580,76,'ellipse;whiteSpace=wrap;html=0;fontFamily=SimSun;fontSize=32;fillColor=#ffffff;strokeColor=#000000;')
    if labels is None:
        label={'A':'平台用户','P':'乘客','D':'司机','M':'管理员','O':'业务调用方','I':'业务调用方'}[code]
        labels=[('left',label,[n for n,*_ in items])]
    side_counts={side:sum(1 for ll in labels if ll[0]==side) for side in ['left','right']}
    side_seen={'left':0,'right':0}
    for k,(side,label,nums) in enumerate(labels):
        x=75 if side=='left' else 1025
        nth=side_seen[side];side_seen[side]+=1
        y=int((nth+1)*height/(side_counts[side]+1))-20
        actor(d,x,y,label)
        cell(root,'actor'+str(k),label,x-53,y-45,106,160,'shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=0;fontFamily=SimSun;fontSize=23;fillColor=#ffffff;strokeColor=#000000;')
        for n in nums:
            xx,yy=pts[n]
            start=(x+30 if side=='left' else x-30,y+8)
            end=(xx-290,yy) if side=='left' else (xx+290,yy)
            route=[start,end]
            for aa,bb in zip(route,route[1:]):line(d,aa,bb)
            ec=edge(root,'assoc'+str(k)+n,'actor'+str(k),code+n)
            waypoints(ec,route[1:-1])
            ec.set('style',ec.get('style')+('entryX=0;entryY=0.5;' if side=='left' else 'entryX=1;entryY=0.5;'))
    # 先画关系，后画不透明椭圆，避免连线盖住用例文字。
    for n,name,x,y in nodes:
        d.ellipse((x-290,y-38,x+290,y+38),fill='white',outline='black',width=2)
        text(d,(x,y),'UC-'+code+n+'  '+name,32)
    for j,(a,b) in enumerate(relations or []):
        x,y=pts[a];xx,yy=pts[b]
        start=(x+290,y);end=(xx+290,yy)
        route=[start,(870,y),(870,yy),end]
        for k,(aa,bb) in enumerate(zip(route,route[1:])):line(d,aa,bb,True,k==2)
        mid=(855,(y+yy)/2)
        # 标签放在两列的空隙中；仅在足够长的关系上使用。
        box=d.textbbox((0,0),'«include»',font=ft(22));ww=box[2]-box[0]
        d.rectangle((mid[0]-ww/2-4,mid[1]-14,mid[0]+ww/2+4,mid[1]+12),fill='white')
        text(d,mid,'«include»',22)
        ec=edge(root,'include'+str(j),code+a,code+b,True)
        ec.set('style',ec.get('style')+'exitX=1;exitY=0.5;entryX=1;entryY=0.5;')
        waypoints(ec,route[1:-1])
    im.save(WORK/('subsystem_'+code+'.png'))

# 总体功能分解图，明确它不是UML用例图或物理部署图。
im=Image.new('RGB',(1100,930),'white');d=ImageDraw.Draw(im)
root=new_page('系统功能结构图',1100,930)
d.rectangle((235,20,865,105),outline='black',width=3);text(d,(550,62),'网约车预约管理系统',33,True)
cell(root,'system','网约车预约管理系统',235,20,630,85)
for i,(code,name,scope,items) in enumerate(SPECS):
    col=i%2;row=i//2;x=25+col*560;y=180+row*245
    d.rectangle((x,y,x+510,y+180),outline='black',width=2)
    text(d,(x+255,y+36),name+'子系统',29,True)
    summaries={'A':'注册、登录、退出\n个人资料、实名、验证码','P':'即时叫车、预约、支付评价\n行程查询、分享、联系人','D':'资质、出收车、接拒单\n行程执行、收入、申诉','M':'用户车辆、审核、异常处理\n计价优惠、统计报表','O':'订单状态、唯一接单、预约超时\n支付核实、结算、日志','I':'智能匹配、路线与ETA\n算法实验和效果评估'}
    text(d,(x+255,y+113),summaries[code],25)
    cell(root,code,name+'子系统\n'+summaries[code],x,y,510,180)
    ec=edge(root,'tree'+code,'system',code)
    # 在左右外侧布线，避免竖线穿过功能盒。
    trunk=10 if col==0 else 1098
    waypoints(ec,[(550,135),(trunk,135),(trunk,y+90)])
    ec.set('style',ec.get('style')+'exitX=0.5;exitY=1;entryX='+('0' if col==0 else '1')+';entryY=0.5;')
    d.line([(550,105),(550,135),(trunk,135),(trunk,y+90),(x if col==0 else x+510,y+90)],fill='black',width=2)
text(d,(550,905),'逻辑功能划分：共享一套账户、订单规则与业务数据。',24)
im.save(WORK/'subsystems.png')
for code,name,scope,items in SPECS:
    # 一般用户登录是前置条件；只对确实必需的公共步骤使用include。
    if code=='A':
        labels=[('left','乘客／司机',['01','02','03','04','05']),('right','管理员',['02','03','04']),('right','短信服务',['06'])]
        diagram(code,name,items,labels,relations=[('01','06')])
    elif code=='O':
        labels=[('left','业务调用方',['01','02','03','06','07']),('right','支付服务',['04','05'])]
        diagram(code,name,items,labels,relations=[('03','08')])
    elif code=='I':
        labels=[('left','业务调用方',['01','02','03','04']),('right','管理员',['05','06'])]
        diagram(code,name,items,labels)
    else:diagram(code,name,items)
DRAWIO.write_bytes(etree.tostring(mx,encoding='utf-8',xml_declaration=True,pretty_print=True))

# 在上一版生成器上进行定点扩展，保留第2章其余需求和模板。
s=(WORK/'build_requirements.py').read_text(encoding='utf-8')
s=s.replace('V0.1','V0.2')
# 保留用户在已打开的V0.1中作出的正文修改。
s=s.replace('退款或冲正如需发生，单独记录处理流水','如果退款，单独记录处理流水')
s=s.replace("para('版本：V0.2  需求初稿','caption')","para('版本：V0.2  子系统与用例细化稿','caption')")
for old in range(9,0,-1):s=s.replace('表2-'+str(old)+' ', '表2-'+str(old+1)+' ')
s=s.replace("figure('workflow.png','图2-2  订单主要业务流程',11.8)","figure('workflow.png','图2-8  订单主要业务流程',11.8)")
s=s.replace("figure('classes.png','图2-3  核心分析类模型',12.5)","figure('classes.png','图2-9  核心分析类模型',12.5)")

extra="""
h('（一）子系统划分与职责边界',3)
p('系统按业务职责划分为六个逻辑子系统：公共账户与认证、乘客业务、司机业务、平台管理、订单与支付、智能服务。逻辑子系统用于需求归类、用例细化和开发协作；本项目仍可采用一个前端工程、一个后端工程和同一数据库部署，无须为每个子系统另建服务。')
p('“用户”是所有平台账户的统称，因此面向叫车者的部分统一命名为“乘客业务”。登录是公共账户能力，普通业务用例通常以已登录为前置条件；不将登录画成每个用例都必须包含的公共步骤。订单与支付统一维护事实及规则，乘客、司机和管理员通过各自入口访问，不各自保存相互独立的订单状态。')
figure('subsystems.png','图2-1  系统功能结构图',11.5)
para('表2-1  子系统职责与需求追踪','caption')
table(['编号','子系统','主要职责与边界','需求追踪'],[
('SS-A','公共账户与认证','账户、会话、角色、实名资料和验证码；不处理派单与行程状态。','FR-01—03'),
('SS-P','乘客业务','乘客叫车与服务入口；订单、支付调用公共能力。','FR-03—12'),
('SS-D','司机业务','资质、出收车、接拒单、行程执行、收入与申诉。','FR-13—19'),
('SS-M','平台管理','用户车辆、审核、异常、规则、活动、报表与实验查看。','FR-20—27、31、34'),
('SS-O','订单与支付','订单唯一接单、状态、预约触发、改派、支付核实、结算及日志。','FR-05—09、15—18、23、28—30'),
('SS-I','智能服务','匹配、路线、ETA与实验；不绕过订单规则直接修改订单。','FR-30—34'),
],[1.4,2.5,6.5,3.0])
p('同一FR可同时关联角色入口与公共能力，表示协作，不表示重复实现。A牵头SS-O及智能派单，B牵头SS-A和SS-P，C牵头SS-D及路径与ETA，D牵头SS-M；公共规则、接口契约及跨模块流程由四人共同评审。')
"""
s=s.replace("h('2.1.2 初始功能提取',3)",extra+"\nh('2.1.2 初始功能提取',3)")

start=s.index("h('（一）用例模型',3)")
end=s.index('\nusecases=[',start)
chunks=["h('（一）按子系统细化用例模型',3)","p('用例编号采用UC-A/P/D/M/O/I加两位顺序号，与六个子系统对应。每个椭圆表示外部参与者可以触发或观察到的交互目标；图中的连线表示参与关系，不表示执行先后。相同参与者可在左右重复绘制以减少连线交叉，仍指同一个角色。')", "p('SS-O和SS-I使用子系统边界，其边界外的业务模块、调度任务或支付结果处理可作为调用参与者；这不代表内部调度器是整个平台的外部用户。步骤先后与异常分支见业务流程图和用例说明。')"]
for j,(code,name,scope,items) in enumerate(SPECS,2):
    chunks.append(f"h('{j-1}．{name}子系统',3)")
    chunks.append('p('+repr(scope)+').paragraph_format.keep_with_next=True')
    chunks.append(f"figure('subsystem_{code}.png','图2-{j}  {name}子系统用例图',11.0)")
    chunks.append("para('用例清单与需求追踪','caption')")
    rows=[('UC-'+code+n,name_,who,fr) for n,name_,who,fr in items]
    chunks.append("table(['用例编号','用例名称','参与者','关联需求'],"+repr(rows)+",[1.85,4.15,3.8,3.6])")
    notes={
      'A':'管理员只能使用预置账户登录及退出，不通过公开注册入口创建管理员。注册必须完成验证码校验，图中include虚线箭头从注册用例指向被包含的校验用例；登录失败、验证码过期等情形放入备选流程。',
      'P':'支付由乘客发起，支付结果由SS-O核实；评价仅对本人已支付完成订单开放。行程取消受订单状态约束，分享和联系人是独立目标，不作为叫车必经步骤。',
      'D':'已审核、已出车、车辆合格是接单前置条件。接单、到达、开始和结束分别作为独立用例，执行顺序由订单状态规则限定，不在用例图中用流程箭头串联。',
      'M':'审核与资料维护分开；异常工单、规则配置和统计分别建模。算法报告查看属于管理员入口，实验计算由智能服务负责，避免重复承担同一算法职责。',
      'O':'业务调用方指乘客、司机或管理员入口，调度任务触发预约与超时。所有成功状态变更必须记录日志，因此UC-O03包含UC-O08；确认支付需验证金额、来源与幂等性，成功后按流程触发结算，不将后续结算误画成每次支付结果通知的必经步骤。',
      'I':'业务调用方分别为订单与支付、乘客业务或司机业务。匹配、路线和ETA能力供业务调用；管理员发起对比实验和误差评估。智能客服仍为备选方案，未在本次用例细化中自动替换已确定的两项AI功能。',
    }
    chunks.append('p('+repr(notes[code])+')')
chunks.append("h('（二）跨子系统关键业务场景说明',3)")
chunks.append("p('下列SC01—SC10描述跨子系统协作的正常与异常流程，用于联调和验收；它们是业务场景汇总，不替代前述原子用例。每个场景同时标明关联用例和原功能需求，保持图、文档及测试的对应关系。')")
s=s[:start]+'\n'.join(chunks)+'\n'+s[end:]

# 原文十组流程改名为场景，避免与49个细分用例编号混淆。
old_names=['UC01 注册与登录','UC02 即时叫车与预约','UC03 派单、抢单与改派','UC04 执行行程','UC05 支付与评价','UC06 查询、导出与分享','UC07 司机审核与出车','UC08 收入查看与申诉','UC09—UC11 管理与异常处置','UC12 报表与算法评估']
for i,old in enumerate(old_names,1):s=s.replace(old,'SC'+str(i).zfill(2)+' '+old.split(' ',1)[1])
mapping={
 'SC01':'UC-A01、A02、A03、A05、A06',
 'SC02':'UC-P01、P02、P03；UC-O01、O07；UC-I03、I04',
 'SC03':'UC-D03、D04；UC-O02、O03；UC-I01',
 'SC04':'UC-D05、D06、D07；UC-O03；UC-I02、I03、I04',
 'SC05':'UC-P06、P07；UC-O04、O05',
 'SC06':'UC-P04、P08、P09；UC-O06',
 'SC07':'UC-D01、D02；UC-M02、M03',
 'SC08':'UC-D08、D09；UC-M06；UC-O05',
 'SC09':'UC-M01—M08；UC-O02、O03、O06',
 'SC10':'UC-M09、M10；UC-I05、I06',
}
s=s.replace('for name,actor_,pre,trigger,main,alt,post,refs in usecases:', 'scenario_mapping='+repr(mapping)+'\nfor name,actor_,pre,trigger,main,alt,post,refs in usecases:')
s=s.replace("('关联需求',refs)","('关联用例',scenario_mapping[name.split(' ',1)[0]]),('关联需求',refs)")
s=s.replace("h('（二）订单流程与业务规则',3)","h('（三）订单流程与业务规则',3)")
s=s.replace("h('（三）分析类模型',3)","h('（四）分析类模型',3)")
s=s.replace("h('（四）人工智能功能与验收要求',3)","h('（五）人工智能功能与验收要求',3)")
s=s.replace("h('（五）关键验收场景与需求追踪',3)","h('（六）关键验收场景与需求追踪',3)")
s=s.replace("'features':len(features)","'subsystems':6,'atomic_usecases':49,'features':len(features)")
assert sum(len(x[3]) for x in SPECS)==49
(WORK/'build_requirements_v02_expanded.py').write_text(s,encoding='utf-8')
exec(compile(s,str(WORK/'build_requirements_v02_expanded.py'),'exec'),{'__file__':str(WORK/'build_requirements_v02_expanded.py'),'__name__':'__main__'})
print('DRAWIO',DRAWIO)
