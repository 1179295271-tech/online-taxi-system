from pathlib import Path
from copy import deepcopy
from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256
from lxml import etree
from PIL import Image, ImageDraw, ImageFont
import json, math, re
from docx import Document
from docx.shared import Cm,Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.text.paragraph import Paragraph
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

WORK=Path(__file__).resolve().parent
ROOT=WORK.parents[1]
SRC=ROOT/'outputs/网约车预约管理系统_需求规格说明书_V0.2.docx'
FINAL=ROOT/'outputs/网约车预约管理系统_需求规格说明书_V0.3.docx'
DIAGRAM=ROOT/'outputs/网约车系统_需求分析图集_V0.3.drawio'
TASK=WORK/'v03';TASK.mkdir(exist_ok=True)
source=Document(SRC)
source_hash=sha256(SRC.read_bytes()).hexdigest()
doc=Document(SRC);body=doc.element.body
original=list(body)
def txt(e):return ''.join(e.xpath('.//w:t/text()'))
start=next(i for i,e in enumerate(original) if txt(e).startswith('2.1.3 系统需求描述'))
end=next(i for i,e in enumerate(original) if txt(e).startswith('2.2  系统性能需求'))
suffix=[deepcopy(e) for e in original[end:] if e.tag!=qn('w:sectPr')]
for e in list(body)[start:]:
    if e.tag!=qn('w:sectPr'):body.remove(e)

# 复用上一版模板的段落和表格构造器，不重新运行旧版生成程序。
base=(WORK/'build_requirements.py').read_text(encoding='utf-8')
helper=base[base.index('def clean_e'):base.index("FONT=r'C:")]
orig_template=Document(r'E:\软件工程实践\2026秋《软件设计与编程实践》实验指导书-AI.docx')
patterns={i:deepcopy(orig_template.element.body[i]) for i in [249,250,251,279,283,291,317]}
ns=globals();exec(compile(helper,'template_helpers','exec'),ns)
base_table=table
def table(headers,rows,widths=None,pattern=283):
    t=base_table(headers,rows,widths,pattern)
    if headers==['项目','说明']:
        for r in t.rows[:-1]:
            for c in r.cells:
                for pp in c.paragraphs:pp.paragraph_format.keep_with_next=True
    for c in t.rows[0].cells:
        for pp in c.paragraphs:pp.paragraph_format.keep_with_next=True
    return t

fig_count=1;table_count=2
def caption(s):return para(s,'caption')
def captable(name,headers,rows,widths):
    global table_count
    table_count+=1;caption(f'表2-{table_count}  '+name)
    return table(headers,rows,widths)
def figure(path,title,width=12.5):
    global fig_count
    fig_count+=1
    pp=doc.add_paragraph();pp.alignment=WD_ALIGN_PARAGRAPH.CENTER
    pp.paragraph_format.first_line_indent=Cm(0);pp.paragraph_format.keep_with_next=True
    pp.add_run().add_picture(str(path),width=Cm(width))
    cp=caption(f'图2-{fig_count}  '+title);cp.paragraph_format.keep_with_next=False

# draw.io：保留上一版七页，新增活动图及分析类模型，所有新图均可编辑。
mx=etree.parse(str(ROOT/'outputs/网约车系统_子系统与详细用例图.drawio')).getroot()
def page(name,w,h):
    d=etree.SubElement(mx,'diagram',id='v03-'+str(len(mx)+1),name=name)
    m=etree.SubElement(d,'mxGraphModel',grid='1',gridSize='10',page='1',pageScale='1',pageWidth=str(w),pageHeight=str(h))
    r=etree.SubElement(m,'root');etree.SubElement(r,'mxCell',id='0');etree.SubElement(r,'mxCell',id='1',parent='0');return r
def cell(r,id,label,x,y,w,h,kind='box'):
    styles={'box':'rounded=1;arcSize=12;','decision':'rhombus;','start':'ellipse;fillColor=#000000;','end':'ellipse;shape=endState;fillColor=#ffffff;','class':'rounded=0;'}
    style=styles[kind]+'whiteSpace=wrap;html=0;fontFamily=SimSun;fontSize=28;strokeColor=#000000;'
    if kind not in ['start','end']:style+='fillColor=#ffffff;'
    c=etree.SubElement(r,'mxCell',id=id,value=label,style=style,vertex='1',parent='1');etree.SubElement(c,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),**{'as':'geometry'});return c
def edge(r,id,a,b,label='',points=None,arrow=True):
    c=etree.SubElement(r,'mxCell',id=id,value=label,source=a,target=b,edge='1',parent='1',style='endArrow='+('block' if arrow else 'none')+';html=0;fontFamily=SimSun;fontSize=24;labelBackgroundColor=#ffffff;')
    g=etree.SubElement(c,'mxGeometry',relative='1',**{'as':'geometry'})
    if points:
        arr=etree.SubElement(g,'Array',**{'as':'points'})
        for x,y in points:etree.SubElement(arr,'mxPoint',x=str(x),y=str(y))
    return c

FONT=r'C:\Windows\Fonts\simsun.ttc';BFONT=r'C:\Windows\Fonts\simhei.ttf'
def ft(s=28,b=False):return ImageFont.truetype(BFONT if b else FONT,s)
def write(d,x,y,s,size=28,b=False):d.multiline_text((x,y),s,font=ft(size,b),fill='black',anchor='mm',align='center',spacing=5)
def arr(d,pts):
    d.line(pts,fill='black',width=3)
    a,b=pts[-2:];angle=math.atan2(b[1]-a[1],b[0]-a[0]);sz=11
    d.polygon([b,(b[0]-sz*math.cos(angle-.45),b[1]-sz*math.sin(angle-.45)),(b[0]-sz*math.cos(angle+.45),b[1]-sz*math.sin(angle+.45))],fill='black')
def label(d,xy,s):
    bb=d.textbbox((0,0),s,font=ft(25));ww=bb[2]-bb[0]
    d.rectangle((xy[0]-ww/2-5,xy[1]-16,xy[0]+ww/2+5,xy[1]+16),fill='white');write(d,*xy,s,25)

def activity(code,title,main,branches,notes=''):
    """主链居中，异常分支在右侧，各分支统一汇入结束结点。"""
    height=300+len(main)*120
    im=Image.new('RGB',(1200,height),'white');d=ImageDraw.Draw(im)
    r=page(title,1200,height);write(d,600,36,title,34,True)
    cx=380;cy=91
    d.ellipse((cx-15,cy-15,cx+15,cy+15),fill='black');cell(r,'start','',cx-15,cy-15,30,30,'start')
    positions={}
    for i,(name,s,kind) in enumerate(main):
        y=180+i*120;positions[name]=(cx,y,kind)
        if kind=='decision':
            poly=[(cx,y-46),(cx+225,y),(cx,y+46),(cx-225,y)];d.polygon(poly,fill='white',outline='black',width=3)
            split=math.ceil(len(s)/2)
            s=s[:split]+'\n'+s[split:] if len(s)>10 else s
            cell(r,name,s,cx-225,y-46,450,92,'decision')
        else:
            d.rounded_rectangle((cx-250,y-36,cx+250,y+36),radius=14,fill='white',outline='black',width=3)
            cell(r,name,s,cx-250,y-36,500,72)
        write(d,cx,y,s,25 if kind=='decision' else 30)
    endy=180+len(main)*120
    d.ellipse((cx-20,endy-20,cx+20,endy+20),outline='black',width=3);d.ellipse((cx-12,endy-12,cx+12,endy+12),fill='black');cell(r,'end','',cx-20,endy-20,40,40,'end')
    prev='start';py=cy+15
    for i,(name,s,kind) in enumerate(main):
        y=positions[name][1];top=y-(46 if kind=='decision' else 36)
        arr(d,[(cx,py),(cx,top)]);lbl='是' if i and main[i-1][2]=='decision' else ''
        if lbl:label(d,(cx-30,(py+top)/2),lbl)
        edge(r,'main'+str(i),prev,name,lbl)
        prev=name;py=y+(46 if kind=='decision' else 36)
    arr(d,[(cx,py),(cx,endy-20)]);edge(r,'finish',prev,'end')
    for j,(src,s) in enumerate(branches):
        x,y,kind=positions[src];bx=925
        d.rounded_rectangle((bx-220,y-42,bx+220,y+42),radius=14,fill='white',outline='black',width=3);write(d,bx,y,s,27)
        cell(r,'branch'+str(j),s,bx-220,y-42,440,84)
        arr(d,[(cx+225,y),(bx-220,y)]);label(d,(650,y-19),'否');edge(r,'reject'+str(j),src,'branch'+str(j),'否')
        route=[(bx+220,y),(1180,y),(1180,endy),(cx+20,endy)]
        arr(d,route);edge(r,'rejectend'+str(j),'branch'+str(j),'end','',route[1:-1])
    if notes:write(d,600,height-30,notes,24)
    im.save(TASK/(code+'.png'));return TASK/(code+'.png')

AD={}
AD['A']=activity('activity_A','注册账户活动图',[
('enter','用户提交手机号、验证码及密码','box'),('valid','验证码和资料有效？','decision'),('unique','手机号未注册？','decision'),('create','系统创建乘客／司机账户','box'),('result','反馈注册成功；司机待审核','box')],[('valid','提示错误并允许重新提交\n本次不创建账户'),('unique','提示账户已存在\n引导登录或更换手机号')])
AD['P']=activity('activity_P','预约用车活动图',[
('input','乘客提交地点、车型和预约时间','box'),('valid','地点及预约时间有效？','decision'),('conflict','无有效订单时间冲突？','decision'),('create','保存预约订单与规则版本','box'),('notify','显示预约信息、触发时间与取消入口','box')],[('valid','提示无路／范围／时间错误\n本次不建单'),('conflict','提示冲突订单和时间\n本次不建单')],'预约进入派单后的接拒单与超时另见订单规则。')
AD['D']=activity('activity_D','司机抢单活动图',[
('choose','司机从听单大厅选择订单','box'),('valid','审核、出车、车型及时间均合格？','decision'),('claim','系统原子校验并尝试绑定订单','box'),('win','唯一占用成功？','decision'),('update','进入待接驾并写入状态日志','box'),('notice','反馈司机及乘客接单结果','box')],[('valid','拒绝接单并说明原因\n订单继续等待'),('win','提示已被接单或已取消\n不新增绑定')])
AD['M']=activity('activity_M','司机资质审核活动图',[
('open','管理员查看待审资料及历史意见','box'),('valid','资料齐全、有效且符合车型规则？','decision'),('pass','记录审核通过及操作者、时间','box'),('notify','通知司机可申请出车','box')],[('valid','记录退回原因并通知司机\n司机补齐后重新提交')],'审核通过不自动出车，仍需司机主动切换状态。')
AD['O']=activity('activity_O','支付结果核实与结算活动图',[
('receive','系统接收支付结果通知','box'),('valid','来源、订单与金额均匹配？','decision'),('success','支付服务确认成功？','decision'),('first','尚未确认过成功收款？','decision'),('commit','一次性更新支付、订单和结算流水','box'),('reply','返回成功回执并通知司乘','box')],[('valid','拒绝确认并记录异常\n保持原订单状态'),('success','记录失败／处理中\n允许查询或重新支付'),('first','返回已有处理结果\n不重复入账')],'写入失败时回滚；待重试核实，不反馈已完成结算。')
AD['I']=activity('activity_I','路径规划与ETA预测活动图',[
('input','业务提交起终点、时段和车型','box'),('valid','坐标及节点在服务范围？','decision'),('route','计算路网可行路径','box'),('reachable','存在可达路线？','decision'),('predict','使用模型或历史速度回退预测ETA','box'),('quote','按规则版本试算费用并返回路线','box')],[('valid','返回地点或坐标错误\n不输出虚构路线'),('reachable','返回不可达原因\n提示重新选择地点')],'响应标明路网、模型／回退方法和规则版本。')
AD['dispatch']=activity('activity_dispatch','智能派单活动图',[
('snapshot','获取待派订单与司机状态快照','box'),('filter','按车型、资格和预约冲突筛选','box'),('any','存在可行候选？','decision'),('match','构建综合成本并生成匹配方案','box'),('claim','提交时再次校验并尝试占用','box'),('valid','当前资格与唯一占用均有效？','decision'),('send','发送指派并进入应答倒计时','box')],[('any','保持待派单并记录原因\n到期按超时规则取消'),('valid','放弃失效匹配并排队重算\n不覆盖其他接单结果')],'拒单、应答超时返回待派单；每轮记录算法与配置版本。')

# 模块与关键用例：从上一版脚本提取数据常量，不运行生成操作。
import ast
tree=ast.parse((WORK/'revise_subsystems.py').read_text(encoding='utf-8'))
SPECS=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='SPECS' for t in n.targets))

# 每条关键用例用同一组字段描述；编号可直接用于测试追踪。
DETAIL={
'A':[
('01','注册账户','乘客、司机；短信服务','尚未注册；可接收验证码','提交手机号、用途验证码和密码','1. 用户申请验证码；系统校验发送间隔。\n2. 用户提交注册资料；系统校验格式、用途、有效期和未使用状态。\n3. 系统校验手机号唯一并创建指定角色账户。\n4. 系统反馈注册结果，司机进入待审核状态。','2a. 验证码错误、过期或已使用：拒绝并提示重新获取。\n3a. 手机号占用：不创建重复账户。\n3b. 重复请求：返回既有处理结果。','成功创建唯一账户；失败不生成残缺账户。','BR-01；FR-01'),
('02','登录系统','乘客、司机、管理员','账户已存在；管理员账户预置','提交登录凭据','1. 用户输入凭据。\n2. 系统校验凭据及账户启停状态。\n3. 系统建立会话并返回对应角色首页。','2a. 凭据错误或账户停用：拒绝进入。\n3a. 会话失效：重新登录；错误提示不泄露密码。','成功建立授权会话；失败保持未登录。','BR-01；FR-02'),
('05','提交实名信息','乘客','已登录；仅维护本人资料','提交实名资料','1. 乘客填写姓名及必要实名材料。\n2. 系统校验格式、文件限制并提交人工审核。\n3. 系统保存实名状态，展示处理结果或进度。','2a. 字段缺失或文件不合法：不提交并定位错误。\n3a. 审核退回：保留原因，允许更正再提交。','本人资料受控保存；人工审核不标称权威联网认证。','BR-01；FR-03')],
'P':[
('02','发起即时叫车','乘客','已登录、实名通过；没有冲突的即时未结束订单','确认即时叫车','1. 乘客选择地点、车型及优惠。\n2. 系统返回路线、预估时长和费用。\n3. 乘客确认；系统再次校验范围、车型和有效订单。\n4. 系统创建唯一订单，保存规则版本并进入待派单。','2a. 无路或超范围：不建单。\n3a. 既有待支付单：提示先支付。\n4a. 重复提交：返回同一订单；无司机时等待并显示状态。','生成可查询的待派单订单；未成功建单不产生收费。','BR-02、04、09；FR-04—05'),
('03','预约未来用车','乘客','已登录、实名通过；选择未来出发时间','提交预约请求','1. 乘客选择地点、车型、时间。\n2. 系统校验30分钟后至7天内，并检查占用区间冲突。\n3. 系统保存预约待触发订单和规则版本。\n4. 系统显示出发前15分钟触发派单的时间。','2a. 无路、时间无效或冲突：提示原因，不建单。\n3a. 重复请求不重复创建。\n4a. 后续取消则不触发；定时任务恢复按当前状态处理。','预约进入待触发状态，可查询或按规则取消。','BR-03—04；FR-06、29'),
('05','取消未开始行程','乘客；有权限管理员','本人订单尚未开始；管理员操作须有原因','确认取消并填写原因','1. 用户查看当前订单并请求取消。\n2. 系统以最新状态检查权限和可取消条件。\n3. 系统原子取消订单、释放关联司机占用并记录原因。\n4. 通知相关用户和调度任务。','2a. 已开始、已完成或已取消：拒绝非法跳转或返回既有结果。\n3a. 与接单竞争：只接受一个合法转换；取消未成功时返回最新状态。','订单已取消，后续预约不触发；本版不收取消费。','BR-07—08；FR-08')],
'D':[
('03','查看听单大厅并抢单','司机','已审核、已出车、车型合格且无时间冲突','选择订单并抢单','1. 系统按资格展示可抢订单。\n2. 司机选择订单发起接单。\n3. 系统再次检查资格及订单最新状态，原子绑定司机与车辆。\n4. 成功后进入待接驾并通知司乘，记录日志。','3a. 已被接单、已取消、资格变化或时间冲突：拒绝，返回原因。\n3b. 并发竞争：最多一个司机成功，不产生双重占用。','成功绑定唯一司机；失败不改变归属。','BR-05、07；FR-15'),
('04','接受或拒绝指派','司机；系统调度','存在给本司机的有效指派','司机应答或应答超时','1. 系统展示订单、预计接驾信息和30秒应答倒计时。\n2. 司机接受时重新校验资格与唯一占用。\n3. 接受成功进入待接驾；拒绝则记录原因并返回待派单。','2a. 资格或订单失效：不绑定并反馈。\n3a. 30秒未应答：记超时并改派。\n3b. 本轮排除已拒司机；达到派单有效期则取消。','接单成功或进入合法的等待／取消分支，留痕可查。','BR-05—07；FR-16'),
('07','结束行程','司机','本人订单处于行程中','确认结束','1. 司机确认到达目的地并结束行程。\n2. 系统校验状态及里程、时长记录。\n3. 按订单保存的计价、优惠版本计算金额。\n4. 保存费用明细，进入待支付并通知乘客。','2a. 里程、时长非法：拒绝结算并提示核查。\n3a. 规则缺失或计算失败：不标为完成，生成待处理异常。\n4a. 重复结束：返回已有费用，禁止重复计收。','正常进入待支付；司机收入在支付成功后才确认。','BR-08—10；FR-17—18')],
'M':[
('02','审核司机资质','管理员','具备审核权限，存在待审材料','提交审核意见','1. 管理员查看驾驶证、行驶证、车辆和历史意见。\n2. 检查完整性、有效性和车型要求。\n3. 选择通过或退回；退回必须填写原因。\n4. 保存操作者、时间和意见并通知司机。','2a. 材料不足或车型不符：退回。\n3a. 并发审核状态已变：提示刷新，不能覆盖他人结论。','形成可追溯审核结论；通过后司机仍须主动出车。','BR-05、12；FR-21'),
('06','处理投诉与申诉','管理员','具备工单权限；存在待处理工单','受理或提交处置结论','1. 查看原始投诉／申诉、证据、订单及日志。\n2. 受理并核查，可记录补充资料请求。\n3. 录入处置依据、措施及结果。\n4. 更新工单状态并通知相关用户。','2a. 证据不足：保持处理中并说明待补充项。\n3a. 涉及退款：另建处理流水，不删除原支付与原评价。\n4a. 无权限或工单状态冲突：拒绝覆盖。','原始材料保留，处理进度及结论可查询。','BR-10、12；FR-19、24'),
('07','配置计价规则','管理员','具有规则配置权限','保存并启用新版本','1. 输入车型、起步里程／含时长、单价及生效时间。\n2. 系统校验取值和版本有效期。\n3. 管理员试算并确认。\n4. 保存新版本及审计记录，新订单按生效规则引用。','2a. 负金额、无效区间或车型停用：拒绝保存。\n4a. 历史订单仍引用原版本，不能用新规则追溯改价。','合法版本按约定生效，历史费用保持一致。','BR-09、12；FR-25')],
'O':[
('03','推进或取消订单','乘客、司机、管理员的业务入口','请求有身份、操作原因及预期订单状态','提交状态转换事件','1. 校验调用身份、归属、目标状态和业务条件。\n2. 读取最新状态并原子尝试变更与资源释放／绑定。\n3. 同时记录原状态、新状态、操作者、时间和原因。\n4. 返回新状态并通知相关入口。','1a. 非法跳转或越权：拒绝。\n2a. 状态竞争失败：返回最新状态。\n3a. 写日志或持久化失败：整体回滚，不返回成功。','状态、关联资源与日志一致；重复操作无重复副作用。','BR-07—08、12；FR-08、17、28'),
('04','确认支付结果','支付服务；乘客发起支付查询','存在支付尝试和关联订单','接收通知或主动查询结果','1. 核验来源，读取服务端可信支付结果。\n2. 比对订单、交易号及金额。\n3. 若成功且未处理，原子确认收款、完成订单并生成结算流水。\n4. 返回确认回执，通知司乘。','1a. 来源无法核验：拒绝。\n2a. 金额不符：记录异常，不确认。\n3a. 失败／处理中：保留状态；重复成功通知返回既有结果。\n3b. 持久化失败：回滚，允许后续重试核实。','每单至多一次成功收款与收入入账，保留各次支付尝试。','BR-10；FR-09、18'),
('07','触发预约与超时','内部调度任务（子系统边界外调用方）','存在待触发或有时限的订单','定时任务到期执行','1. 扫描当前时间已到期订单。\n2. 重读订单状态；有效预约到触发点进入待派单。\n3. 指派超时返回待派单；派单有效期结束未接单则取消。\n4. 保存日志并通知相关用户。','2a. 已取消／已处理：跳过。\n2b. 重复任务：只允许一次状态转换。\n3a. 任务中断：恢复后按当前状态和截止时间重判，不补发过期指派。','按时间规则处理一次，任务重试不重复建单或派单。','BR-03、06、12；FR-29')],
'I':[
('01','匹配订单与司机','订单与支付子系统','提供订单、司机位置、资格与配置快照','发起一轮派单计算','1. 按车型、出车、资格和预约占用过滤。\n2. 计算接驾距离、ETA、评分和负载的综合成本。\n3. 匹配可行订单—司机对，允许部分订单不匹配。\n4. 返回匹配、原因、成本组成和算法版本，由订单侧再次校验后提交。','1a. 无候选：返回不可匹配原因，保持等待。\n3a. 数量不等或禁配项：不强行匹配。\n4a. 状态已变化：放弃失效结果，排队重算。','返回可解释匹配建议，不绕过订单唯一占用。','BR-05—07；FR-30'),
('03','规划送达路线','乘客或司机业务入口','有统一坐标系和可用路网','请求起终点路线','1. 校验起终点范围并映射节点。\n2. 使用非负权重有向路网规划路线。\n3. 输出路段序列、距离和路网版本，供界面绘制。','1a. 范围外或坐标无效：返回明确错误。\n2a. 不可达：不以直线冒充道路路线。\n2b. 同节点：返回零路程可行结果。','返回合法路线或明确不可达原因。','BR-02；FR-32'),
('04','预测时长与预估费','乘客或司机业务入口','路线及车型有效，有规则版本','请求预测','1. 提取距离、时段、历史速度等信息。\n2. 模型有效时预测时长；不足时回退历史平均速度并标注。\n3. 计算预计到达时刻和按规则试算的预估费。\n4. 返回时长、费用和方法／版本。','2a. 无模型且无有效历史速度：说明无法预测，不返回虚构精度。\n3a. 规则不存在：返回预估费不可用并说明。','显示预估及依据；实际收费仍以完成行程记录计算。','BR-09；FR-33')],
}

h('2.1.3 系统需求描述',3)
p('本节采用角色分析、用例建模和面向对象分析方法描述系统需求。先确定参与者及其目标，再列出用例并按六个子系统展开关键用例说明与活动图，最后从业务概念中筛选分析类、分配职责与协作者并形成分析类模型。原有FR、BR等需求编号保持可追踪。')
h('（一）角色分析',3)
captable('角色与外部参与者列表',['编号','角色／参与者','职责及使用目标','权限与边界'],[
('ACT-01','乘客','实名登记、即时叫车与预约、跟踪、支付、评价、查询分享。','仅操作本人资料和订单；共享页按授权展示。'),
('ACT-02','司机','提交资质车辆、出收车、接拒单、执行行程、查询收入与申诉。','审核通过才可出车；仅执行本人已接订单。'),
('ACT-03','管理员','审核、资源管理、异常处置、规则配置、统计与算法评估。','按管理权限操作；敏感动作留审计记录。'),
('EXT-01','短信服务','发送验证码并返回发送／校验结果。','外部支持参与者；不赋予业务管理权限。'),
('EXT-02','支付服务','接收交易请求，返回可核实的支付结果。','支付成功由服务端核实；不能由前端自行确认。'),
('EXT-03','地图数据服务','提供底图、地点检索或公开许可路网数据。','可用简化路网适配；数据来源及坐标系明确。'),
],[1.5,2.0,5.2,4.7])
p('定时扫描、算法计算和日志写入是平台内部行为，不作为整个平台的外部用户。在订单或智能子系统的局部图中，“业务调用方”“调度任务”表示位于该子系统边界之外的其他模块或内部触发源；主要用户角色仍只有乘客、司机和管理员。')

h('（二）用例总表与优先级',3)
p('用例编号沿用UC-A、UC-P、UC-D、UC-M、UC-O、UC-I及两位顺序号。高优先级支撑业务闭环、正确性或两项AI必做能力；中优先级安排在主流程之后实现，仍属于本版承诺范围。优先级不表示可以删除指导书要求。详细用例与活动图选取跨模块风险较高或具有分支的目标展开，其余用例由下表、FR清单、BR规则及界面／接口需求共同约束。')
rows=[]
medium={'A04','P07','P08','P09','P10','D08','D09','M08','M09','M10','O06'}
for code,name,scope,items in SPECS:
    for n,title,who,fr in items:
        rows.append(('UC-'+code+n,title,who,'中' if code+n in medium else '高',fr))
captable('系统用例总表',['用例编号','用例名称','参与者','优先级','关联需求'],rows,[1.75,4.3,3.25,1.0,3.1])

h('（三）分模块用例建模',3)
p('子系统职责与总体功能结构见2.1.1。下列每个模块包含用例图、关键用例说明和活动图。用例图表达参与关系及包含关系；主事件流描述用户与系统的交互；活动图表达先后、条件与结束结果。已登录一般作为前置条件，不在所有业务用例中重复画为include。')
for k,(code,name,scope,items) in enumerate(SPECS,1):
    h(f'{k}．{name}子系统',3)
    p(scope).paragraph_format.keep_with_next=True
    figure(WORK/f'subsystem_{code}.png',name+'子系统用例图',11.8)
    if code=='A':p('管理员使用预置账户，不通过公开入口注册。图中乘客／司机表示共享账户能力，实名提交UC-A05仅由乘客发起；具体参与者以用例总表为准。注册必须校验验证码，失败提示属于备选流程。')
    if code=='O':p('该图为局部子系统图：业务调用方包含乘客、司机、管理员入口及调度任务。推进或取消订单必写状态日志，支付通知仅在核实成功且未处理时触发一次结算。')
    if code=='I':p('业务调用方为订单与支付、乘客或司机模块；管理员运行实验。智能客服仍属备选，未替换当前智能派单及路径与ETA两项功能。')
    for n,title,who,pre,trigger,main,alt,post,refs in DETAIL[code]:
        captable('UC-'+code+n+' '+title+'用例说明',['项目','说明'],[
        ('用例编号／名称','UC-'+code+n+' '+title),('描述','完成'+title+'并反馈可查询的业务结果。'),('参与者',who),('前置条件',pre),('触发条件',trigger),('主事件流',main),('备选／异常流',alt),('后置条件',post),('关联规则与需求',refs)],[2.2,11.2])
    figure(AD[code],{'A':'注册账户','P':'预约用车','D':'司机抢单','M':'司机资质审核','O':'支付结果核实与结算','I':'路径规划与ETA预测'}[code]+'活动图',11.5)
    if code=='O':p('活动图的异常分支均结束本次处理；支付失败可以由用户另发支付请求，处理中的结果可再次查询。成功写入需保证订单、支付、结算一致；重复成功通知直接返回既有结果。')
    if code=='I':figure(AD['dispatch'],'智能派单活动图',11.5)

# 从上一版保留现有业务规则、AI验收和关键验收内容；跨模块场景不重复18条关键用例。
oldbody=source.element.body
def copy_range(begin,finish):
    a=next(i for i,e in enumerate(oldbody) if txt(e).startswith(begin))
    b=next(i for i,e in enumerate(oldbody) if i>a and txt(e).startswith(finish))
    for e in list(oldbody)[a:b]:
        if e.tag!=qn('w:sectPr'):body.insert(len(body)-1,deepcopy(e))
copy_range('（三）订单流程与业务规则','（四）分析类模型')

h('（五）候选类提取与筛选',3)
p('从用户需求、用例主事件流和业务规则提取名词性概念：账户、乘客、司机、管理员、实名材料、驾驶证、行驶证、车辆、车型、紧急联系人、订单、预约、订单状态、司机位置、路线、ETA、派单、计价规则、优惠活动、支付、支付记录、结算流水、评价、投诉、申诉、异常工单、状态日志和行程单。候选概念并非都应成为实体类，应依据是否有独立信息、生命周期和业务规则筛选。')
candidates=[
('账户','保留','UserAccount','保存身份、角色和账户状态，不能用登录行为代替。'),
('乘客','合并身份','UserAccount的乘客角色','本版乘客资料依附账户，紧急联系人独立关联。'),
('司机','保留','DriverProfile','有资质、评分和出车状态等独立业务信息。'),
('管理员','角色化','UserAccount的管理员角色','权限和职责独立，暂不需继承实现，避免角色与代码结构绑定。'),
('实名材料／驾驶证／行驶证','保留','QualificationSubmission','需记录材料类型、审核状态、意见和版本。'),
('车辆','保留','Vehicle','有独立车牌、车型和审核／启用状态。'),
('车型','保留配置','VehicleType','车型名称、启停与规则适用性由平台维护。'),
('紧急联系人','保留','EmergencyContact','联系方式和授权维护范围独立。'),
('订单／预约','合并','RideOrder','预约用订单类型、出发时间和触发状态表达。'),
('订单状态','属性／枚举','RideOrder.status','状态值不是独立业务实体；变更过程另写日志。'),
('司机位置','值对象／时序数据','DriverLocation','包含坐标、坐标系和采集时间，不能只存经纬度。'),
('路线','结果值对象','RouteResult','保存路径、距离和路网版本，可按需要保留快照。'),
('ETA','预测结果属性','EtaResult','表示时长、方法和模型版本，无独立用户身份。'),
('派单／路径规划／预测','控制职责','Dispatch／Routing／Eta服务','描述计算及协调行为，不作为交易实体。'),
('计价规则','保留版本对象','PricingRuleVersion','历史订单需绑定生效版本，规则可追溯。'),
('优惠活动','保留','Promotion','有有效期、条件、额度及限次规则。'),
('支付','行为','确认支付用例','一次交易事实以支付记录表达。'),
('支付记录','保留','PaymentRecord','多次尝试、交易号、金额和结果均需追踪。'),
('结算流水','保留','SettlementEntry','支付后收入入账需幂等且可核对。'),
('评价','保留','Review','评分、内容和归属需独立保存。'),
('投诉／申诉／异常工单','合并类型','ServiceTicket','统一工单类型，保留原始证据和处理过程。'),
('状态日志','保留','OrderStatusLog','不可覆盖地追踪每次合法状态转换。'),
('行程单','派生输出','导出文件','由订单、路线及费用生成，不另作交易真值。'),
('实验报告','结果记录','AlgorithmRun','保留数据版本、随机种子、指标与失败原因。'),
]
captable('候选概念筛选表',['候选概念','筛选结论','选定名称／表示','保留、合并或排除理由'],candidates,[2.5,1.65,3.65,5.6])

h('（六）分析类的职责与协作者',3)
p('以下采用CRC（Class–Responsibility–Collaborator，类—职责—协作者）方式分配职责。实体负责业务信息与自身规则，边界负责与用户或外部服务交互，控制对象负责协调；分析阶段不提前规定数据库字段类型、框架类名或接口路径。')
CRC=[
('UserAccount 账户','实体','保持账户身份、角色、启停和实名状态；限制本人资料访问。','DriverProfile、EmergencyContact、RideOrder、QualificationSubmission'),
('DriverProfile 司机档案','实体','记录审核、出车、评分与当前服务资格；说明可接单条件。','UserAccount、Vehicle、QualificationSubmission、RideOrder'),
('Vehicle／VehicleType 车辆与车型','实体／配置','维护归属、车型、启用与审核信息；确认车型适用条件。','DriverProfile、PricingRuleVersion、RideOrder'),
('QualificationSubmission 资质提交','实体','保留材料、提交版本、审核结论及意见，支持退回再提交。','UserAccount、DriverProfile、Vehicle、管理员边界'),
('EmergencyContact 紧急联系人','实体','保存乘客授权联系人及联系方式，限制查看与修改。','UserAccount、行程分享边界'),
('RideOrder 行程订单','实体','保持乘客、司机车辆、时间、状态及费用；校验合法转换和预约冲突。','UserAccount、DriverProfile、Vehicle、PaymentRecord、PricingRuleVersion、OrderStatusLog'),
('PricingRuleVersion／Promotion','规则实体','保存生效版本、费用组成和优惠限制，为订单试算／结算提供依据。','RideOrder、VehicleType、管理员边界'),
('PaymentRecord 支付记录','实体','保存每次交易尝试、金额和可信结果，确认唯一成功收款。','RideOrder、支付网关边界、SettlementEntry'),
('SettlementEntry 结算流水','实体','记录司机收入入账与处理流水；防止重复结算。','RideOrder、PaymentRecord、DriverProfile'),
('Review／ServiceTicket','实体','保存评价、投诉申诉材料、处理状态及依据，不覆盖原始内容。','RideOrder、UserAccount、DriverProfile、管理员边界'),
('OrderStatusLog 状态日志','实体','追踪原新状态、操作者、时间和原因，供订单轨迹和审计查询。','RideOrder、账户、订单控制对象'),
('DriverLocation／RouteResult／EtaResult','值对象','表达带时间位置、合法路径及预测依据；标明过期与回退。','DriverProfile、RideOrder、路网数据、算法控制对象'),
('OrderController 订单控制','控制','协调幂等建单、唯一接单、状态与日志一致性、预约和超时。','RideOrder、司机档案、派单控制、支付控制、内部定时触发'),
('Dispatch／Routing／Eta控制','控制','筛选并匹配、计算路线、预测时长，返回版本与不可用原因。','订单控制、司机位置、规则、路网、AlgorithmRun'),
('AlgorithmRun 算法运行记录','结果实体','保存数据划分、配置、种子、指标、样本数及失败情况。','算法控制、管理员边界'),
('司乘管理界面／外部服务适配器','边界','呈现操作与反馈，接收短信、地图、支付结果；不自行更改订单真值。','账户、订单控制、算法控制、支付记录'),
]
for name,kind,resp,collab in CRC:
    captable(name+'职责与协作者',['项目','说明'],[('分析类／类别',name+'（'+kind+'）'),('职责',resp),('协作者',collab)],[2.2,11.2])

# 9个核心实体可视化；补充实体在关系表中明确，避免把所有对象挤成难读的大图。
def domain():
    w,h=1500,1500;im=Image.new('RGB',(w,h),'white');d=ImageDraw.Draw(im);r=page('核心分析类模型',w,h)
    names=[('UserAccount','账户',['accountId、role、status','realNameStatus']),('DriverProfile','司机档案',['driverId、auditStatus','onlineStatus、rating']),('Vehicle','车辆',['vehicleId、plate、type','auditStatus、enabled']),('PaymentRecord','支付记录',['paymentId、amount、status','gatewayTradeNo']),('RideOrder','行程订单',['orderId、type、status','departureTime、amount']),('OrderStatusLog','状态日志',['logId、from、to','operator、time、reason']),('Review','评价',['reviewId、score、text','createdAt']),('PricingRuleVersion','计价规则版本',['ruleId、version','effectiveAt','baseFare、distanceRate']),('ServiceTicket','异常工单',['ticketId、type、status','evidence、resolution'])]
    positions={}
    for k,(id,name,attrs) in enumerate(names):
        x=50+(k%3)*500;y=100+(k//3)*480;positions[id]=(x,y)
        d.rectangle((x,y,x+400,y+220),outline='black',width=3)
        write(d,x+200,y+38,name+'\n'+id,29,True);d.line([(x,y+80),(x+400,y+80)],fill='black',width=2)
        write(d,x+200,y+150,'\n'.join(attrs),28)
        cell(r,id,name+'\n'+id+'\n────────────\n'+'\n'.join(attrs),x,y,400,220,'class')
    links=[
    ('UserAccount','DriverProfile',[(450,210),(550,210)],'1','0..1'),
    ('DriverProfile','Vehicle',[(950,210),(1050,210)],'1','0..*'),
    ('DriverProfile','RideOrder',[(750,320),(750,580)],'0..1','0..*'),
    ('UserAccount','RideOrder',[(450,320),(550,580)],'1','0..*'),
    ('Vehicle','RideOrder',[(1050,320),(950,580)],'0..1','0..*'),
    ('PaymentRecord','RideOrder',[(450,690),(550,690)],'0..*','1'),
    ('RideOrder','OrderStatusLog',[(950,690),(1050,690)],'1','0..*'),
    ('RideOrder','Review',[(550,800),(450,1060)],'1','0..1'),
    ('RideOrder','PricingRuleVersion',[(750,800),(750,1060)],'0..*','1'),
    ('RideOrder','ServiceTicket',[(950,800),(1050,1060)],'1','0..*'),
    ]
    for k,(a,b,pts,m1,m2) in enumerate(links):
        d.line(pts,fill='black',width=3)
        aa,bb=pts
        # 多重性分别靠近关联两端，在空白区显示。
        if aa[1]==bb[1]:
            write(d,aa[0]+30,aa[1]-34,m1,27);write(d,bb[0]-35,bb[1]+36,m2,27)
        else:
            write(d,aa[0]+45,aa[1]+35,m1,29);write(d,bb[0]+45,bb[1]-35,m2,29)
        ec=edge(r,'relation'+str(k),a,b,'',arrow=False)
        ec.set('style',ec.get('style')+'exitX='+str((aa[0]-positions[a][0])/400)+';exitY='+str((aa[1]-positions[a][1])/220)+';entryX='+str((bb[0]-positions[b][0])/400)+';entryY='+str((bb[1]-positions[b][1])/220)+';')
        etree.SubElement(ec,'Object',sourceMultiplicity=m1,targetMultiplicity=m2)
        # 可编辑模型使用独立标签，导入draw.io即可调整。
        for n,(pt,m) in enumerate([(aa,m1),(bb,m2)]):cell(r,'multi'+str(k)+str(n),m,pt[0]+10,pt[1]+(10 if n==0 else -45),80,36,'class')
    write(d,750,1440,'关联线两端标注多重性；补充实体及约束见关系说明表。',30)
    im.save(TASK/'domain.png');return TASK/'domain.png'

h('（七）分析类模型与关系约束',3)
figure(domain(),'核心分析类模型',13.2)
p('图中只绘制核心实体及必要属性，不加入SQL类型、索引或框架方法。角色采用账户的role表达，司机档案作为独立业务信息关联账户。多重性说明某个对象可关联对方多少个对象；例如一个订单对应一名乘客，接单前司机和车辆均可为空。')
captable('分析类关联及约束',['关联','多重性与业务约束'],[
('账户—司机档案','账户0..1份司机档案；每份档案对应1个账户。'),('司机档案—车辆','司机可登记0..*车辆，每辆车归属1名司机；出车时只选一辆合格车。'),('账户—订单','乘客账户可有0..*订单，每订单对应1个乘客账户。'),('司机／车辆—订单','司机／车可服务多笔历史订单；每订单接单前0个、接单后各1个。并行执行与预约冲突另受BR-05约束。'),('订单—支付记录','订单有0..*次支付尝试；每记录属于1订单；成功收款至多1次。'),('订单—评价／状态日志','每订单0..1评价、0..*日志；每评价或日志属于1订单。'),('订单—计价版本／优惠','每订单引用1计价版本，可应用0..1有效优惠；同规则／活动可供多订单使用。'),('订单—工单','订单有0..*工单，每工单关联1订单，类型区分投诉、爽约和评价申诉。'),('账户—紧急联系人','乘客账户可维护0..*联系人，每联系人归属1账户。'),('司机／车辆—资质提交','可有多次提交版本，每份提交明确关联账户及需审核的司机／车辆对象。'),('订单—结算流水','每订单可有多条处理流水，正常司机收入入账至多1次，冲正／退款不覆盖原记录。'),('算法运行记录','每次运行保存1套数据及配置版本，可包含多个匹配／预测结果；业务结果关联相应版本。'),
],[3.9,9.5])
p('需求—模型—测试的追踪方式为：FR明确功能目标，UC描述交互，BR限定规则，分析类分配业务职责，AC/NFR给出验收条件。活动图中的成功、失败、重复及超时分支应分别形成测试场景。')

copy_range('（五）人工智能功能与验收要求','2.2  系统性能需求')
for e in suffix:body.insert(len(body)-1,e)

# 对整份文档的图表题注按出现顺序编号；保持2.2—2.4标题与正文完全一致。
figs=tables=0
for pp in doc.paragraphs:
    old=pp.text
    if re.match(r'^图2-\d+\s',old):
        figs+=1;new=re.sub(r'^图2-\d+',f'图2-{figs}',old)
    elif re.match(r'^表2-\d+\s',old):
        tables+=1;new=re.sub(r'^表2-\d+',f'表2-{tables}',old)
    elif old.startswith('（三）订单流程与业务规则'):new='（四）订单流程与业务规则'
    elif old.startswith('（五）人工智能功能与验收要求'):new='（八）人工智能功能与验收要求'
    elif old.startswith('（六）关键验收场景与需求追踪'):new='（九）关键验收场景与需求追踪'
    elif old.startswith('版本：V0.2'):new='版本：V0.3  需求分析完善稿'
    else:continue
    # 在源段落中替换可见文本，保留段落和首个run格式。
    runs=pp.runs
    if runs:
        runs[0].text=new
        for run in runs[1:]:run.text=''
    else:pp.add_run(new)
doc.core_properties.title='基于人工智能的网约车预约管理系统——需求规格说明书'
doc.core_properties.subject='指导书第2章；V0.3需求分析完善稿'
doc.core_properties.last_modified_by='四人项目组'
tmp=TASK/'generated.docx';doc.save(tmp)
with ZipFile(SRC) as z,ZipFile(tmp) as g:
    old={n:z.read(n) for n in z.namelist() if not n.endswith('/')}
    generated={n:g.read(n) for n in g.namelist() if not n.endswith('/')}
    mutable={'word/document.xml','word/_rels/document.xml.rels','docProps/core.xml','[Content_Types].xml'}
    merged=dict(old)
    for n in mutable:merged[n]=generated[n]
    for n in generated:
        if n.startswith('word/media/'):merged[n]=generated[n]
    with ZipFile(FINAL,'w',ZIP_DEFLATED) as out:
        for n,v in merged.items():out.writestr(n,v)
    preserved=[n for n in old if n not in mutable and not n.startswith('word/media/')]
    assert all(old[n]==merged[n] for n in preserved)
DIAGRAM.write_bytes(etree.tostring(mx,encoding='utf-8',xml_declaration=True,pretty_print=True))
assert sha256(SRC.read_bytes()).hexdigest()==source_hash
info={'source':str(SRC),'source_sha256':source_hash,'output':str(FINAL),'figures':figs,'tables':tables,'detailed_usecases':sum(len(v) for v in DETAIL.values()),'usecases':len(rows),'activities':7,'crc_cards':len(CRC),'candidates':len(candidates),'drawio_pages':len(mx),'preserved_parts':preserved}
(TASK/'build_info.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(info,ensure_ascii=False))
