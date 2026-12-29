"""V0.2只绘制重要用例的BCE鲁棒图、序列图与必要总体图。"""
from figures import Diagram,grid,PAGES,save_drawio
import math

def icon(d,x,y,label,kind):
    # x,y是图符中心。统一使用经典BCE符号。
    if kind=='actor':
        d.rect(x-18,y-46,36,36,'',kind='end')
        d.line(x,y-10,x,y+35,arrow=False)
        d.line(x-30,y+7,x+30,y+7,arrow=False)
        d.line(x,y+35,x-25,y+65,arrow=False)
        d.line(x,y+35,x+25,y+65,arrow=False)
    else:
        d.rect(x-30,y-30,60,60,'',kind='end')
        if kind=='boundary':
            d.line(x-48,y-30,x-48,y+30,arrow=False)
            d.line(x-48,y,x-30,y,arrow=False)
        elif kind=='control':
            d.line(x+10,y-42,x-18,y-31,arrow=True)
        else:d.line(x-32,y+36,x+32,y+36,arrow=False)
    d.text(x-112,y+(70 if kind=='actor' else 42),224,52,label,22)
    return d

def robustness(case):
    d=Diagram('鲁棒图-'+case['title'],1000,400)
    roles=case['roles']
    points=[(78,185),(300,185),(560,185),(770,65),(770,185),(770,305)]
    for i,(label,kind) in enumerate(roles):
        x,y=points[i]
        icon(d,x,y,label if i<3 else '',kind)
        if i>=3:d.text(815,y-22,180,62,label,22)
    for a,b,text in case['links']:
        x,y=points[a];xx,yy=points[b]
        left=x<xx
        d.line(x+35 if left else x-35,y,xx-40 if left else xx+40,yy,text,size=20)
    return d

def sequence(case):
    parts=case['sequence_roles']
    messages=case['messages']
    gap=67;head=160
    d=Diagram('序列图-'+case['title'],1000,head+len(messages)*gap+45)
    xs=[105+i*(790/(len(parts)-1)) for i in range(len(parts))]
    for i,(label,x) in enumerate(zip(parts,xs)):
        d.rect(x-89,8,178,87,label,size=21)
        d.line(x,95,x,d.h-15,dashed=True,arrow=False)
    for k,(a,b,lab,*ret) in enumerate(messages):
        y=head+k*gap
        d.rect(xs[b]-4,y-6,8,26,'',fill='#eeeeee')
        if a==b:
            d.line(xs[a],y,xs[a]+70,y,arrow=False)
            d.line(xs[a]+70,y,xs[a]+70,y+24,arrow=False)
            d.line(xs[a]+70,y+24,xs[a],y+24,arrow=True)
            d.text(xs[a]+75,y-14,180,50,str(k+1)+' '+lab,19)
        else:
            d.line(xs[a],y,xs[b],y,f'{k+1} {lab}',dashed=bool(ret and ret[0]),size=21)
    return d

CASES=[
dict(module='SS-A',id='UC-A01',title='用户注册',description='校验验证码后创建唯一手机号账户。验证码消费与账户创建在同一事务完成。',
roles=[('乘客/司机','actor'),('注册页面','boundary'),('注册控制器','control'),('验证码记录','entity'),('用户账户','entity'),('短信服务','boundary')],
links=[(0,1,'1 提交'),(1,2,'2 注册'),(2,3,'3 校验并消费'),(2,4,'4 创建账户'),(2,5,'发送/核验')],
sequence_roles=['用户','注册页面','注册控制器','验证码记录','用户账户'],
messages=[(0,1,'提交手机号、验证码和密码'),(1,2,'register(cmd,key)'),(2,3,'校验用途、有效期及一次使用'),(3,2,'通过或校验失败',True),(2,4,'创建账户，手机号唯一'),(2,3,'消费验证码，与账户同事务'),(2,1,'返回成功或字段错误',True)],
exception='错误、过期、已使用或60秒内重复发送均被拒绝；手机号重复时事务回滚。'),
dict(module='SS-P',id='UC-P02、UC-P03',title='即时与预约下单',description='乘客核对路线、预计时长和费用后确认下单。即时单进入待派单，预约单保存到期触发时刻。',
roles=[('乘客','actor'),('叫车页面','boundary'),('下单控制器','control'),('路线与报价','entity'),('行程订单','entity'),('优惠占用','entity')],
links=[(0,1,'1 确认报价'),(1,2,'2 建单'),(2,3,'3 复核报价'),(2,4,'4 创建订单'),(2,5,'5 预留优惠')],
sequence_roles=['乘客','叫车页面','下单控制器','路线与报价','订单/优惠'],
messages=[(0,1,'选择地点、车型和出发时间'),(1,2,'申请路线、ETA和报价'),(2,1,'返回quote_id及费用',True),(0,1,'确认下单'),(1,2,'create(quote_id,key)'),(2,3,'复核报价、区域与时间冲突'),(2,4,'事务写订单、预留优惠和日志'),(2,1,'返回即时/预约订单',True)],
exception='预约时间为30分钟后至7天内，提前15分钟派单。报价变化须重新确认，无路或冲突时不建单。'),
dict(module='SS-D',id='UC-D03、UC-D04',title='司机接单',description='主动抢单和接受系统指派使用同一接单服务。对订单和司机两端占用进行事务校验。',
roles=[('司机','actor'),('司机工作台','boundary'),('接单控制器','control'),('司机档案','entity'),('行程订单','entity'),('指派/状态日志','entity')],
links=[(0,1,'1 接受'),(1,2,'2 接单'),(2,3,'3 锁司机'),(2,4,'4 绑定订单'),(2,5,'5 记录结果')],
sequence_roles=['司机','工作台','接单控制器','司机档案','订单/日志'],
messages=[(0,1,'抢单或接受指派'),(1,2,'accept(order_id,key)'),(2,3,'锁定并校验资格与占用'),(2,4,'锁订单并复核状态和期限'),(2,4,'条件更新归属及状态'),(2,3,'占用司机，与订单同事务'),(2,4,'追加日志并提交'),(2,1,'成功或409状态冲突',True)],
exception='同单最多一人成功，同司机不能同时占用冲突行程。拒单或30秒应答超时进入改派，原结果失效。'),
dict(module='SS-M',id='UC-M02',title='司机资质审核',description='管理员检查材料版本并记录通过或退回结论，审核结果同步影响出车资格。',
roles=[('管理员','actor'),('资质审核页','boundary'),('审核控制器','control'),('资质提交','entity'),('司机/车辆','entity'),('审计记录','entity')],
links=[(0,1,'1 审核'),(1,2,'2 提交结论'),(2,3,'3 核对版本'),(2,4,'4 更新资格'),(2,5,'5 记录意见')],
sequence_roles=['管理员','审核页面','审核控制器','资质提交','司机/审计'],
messages=[(0,1,'查看授权材料'),(1,2,'提交结论、版本和意见'),(2,3,'锁定并检查当前版本'),(3,2,'待审核或版本冲突',True),(2,3,'保存通过/退回结论'),(2,4,'更新资格并追加审计'),(2,1,'返回结果并通知司机',True)],
exception='退回必须填写理由，重新提交生成新版本。被替代或已审核的旧版本不能覆盖更新。'),
dict(module='SS-O',id='UC-D07、UC-O03',title='行程结束计费',description='司机结束载客行程后，以实际载客里程和时长按锁定规则计费，冻结账单并进入待支付。',
roles=[('司机','actor'),('行程页面','boundary'),('结算控制器','control'),('载客观测','entity'),('订单/计价版本','entity'),('优惠占用','entity')],
links=[(0,1,'1 结束'),(1,2,'2 结算'),(2,3,'3 核对实测'),(2,4,'4 冻结账单'),(2,5,'5 复核门槛')],
sequence_roles=['司机','行程页面','结算控制器','载客观测','订单/优惠'],
messages=[(0,1,'确认结束行程'),(1,2,'end_trip(id,key)'),(2,3,'核对载客米数和秒数'),(3,2,'实际观测或数据异常',True),(2,4,'按锁定版本计费并复核优惠'),(2,4,'保存账单，释放司机，记日志'),(2,1,'返回待支付及费用差额',True)],
exception='接驾及上车前等候不计费；观测异常建立工单，不以预测值代替实际值。重复结束返回原账单。'),
dict(module='SS-O',id='UC-P06、UC-O04、UC-O05',title='支付与司机结算',description='支付服务核实订单、金额和渠道结果后，一次性完成订单、优惠核销和司机收入入账。',
roles=[('乘客','actor'),('支付页面','boundary'),('支付控制器','control'),('支付服务','boundary'),('订单/支付记录','entity'),('优惠/收入流水','entity')],
links=[(0,1,'1 支付'),(1,2,'2 请求'),(2,3,'3 核实渠道'),(2,4,'4 确认结果'),(2,5,'5 核销入账')],
sequence_roles=['支付页面','支付控制器','支付服务','支付记录','订单/流水'],
messages=[(0,1,'支付已冻结金额'),(1,3,'建立唯一在途尝试'),(1,2,'initiate(原请求键)'),(2,1,'可信通知或查询结果',True),(1,2,'核对来源、订单及金额'),(1,3,'确认成功并去重'),(1,4,'完成订单、核销优惠、收入入账'),(1,0,'提交后返回权威状态',True)],
exception='结果未知保留UNKNOWN并按原请求键查询，不能重复扣款。重复成功通知不重复核销、收费或结算。'),
dict(module='SS-I',id='UC-I01',title='智能派单',description='在合格司机与待派订单间构建加权成本，使用匈牙利算法形成批量指派建议，提交前再次验证。',
roles=[('调度任务','actor'),('派单调用接口','boundary'),('派单控制器','control'),('订单快照','entity'),('司机快照','entity'),('指派记录','entity')],
links=[(0,1,'1 触发'),(1,2,'2 计算'),(2,3,'3 取订单'),(2,4,'4 计算成本'),(2,5,'5 提交建议')],
sequence_roles=['调度任务','派单接口','派单控制器','订单/司机快照','指派记录'],
messages=[(0,1,'触发一轮派单'),(1,2,'match(snapshot)'),(2,3,'筛资格、占用、时效与可达性'),(2,3,'计算距离、ETA、评分、负载'),(2,2,'匈牙利求解'),(2,4,'复核后保存指派及成本版本'),(2,1,'返回匹配及未匹配原因',True)],
exception='无可行组合保持等待，矩阵数量不等用虚拟等待项处理。竞争失效结果丢弃重算，不覆盖抢单结果。'),
dict(module='SS-I',id='UC-I02、UC-I03、UC-I04',title='路径规划与ETA预测',description='在独立有向路网上用Dijkstra规划接驾和送达路径，随机森林或历史均速预测分段时长，并提供送达段费用预估。',
roles=[('业务调用方','actor'),('路线预测接口','boundary'),('路线预测控制器','control'),('独立路网','entity'),('模型/历史速度','entity'),('路线与报价','entity')],
links=[(0,1,'1 请求'),(1,2,'2 计算'),(2,3,'3 求最短路'),(2,4,'4 预测时长'),(2,5,'5 保存结果')],
sequence_roles=['业务调用方','路线预测接口','路线预测控制器','路网/模型','路线与报价'],
messages=[(0,1,'起终点、时刻和车型'),(1,2,'route_and_eta(cmd)'),(2,3,'Dijkstra最短距离路径'),(3,2,'边序列和距离或不可达',True),(2,3,'RF预测，失效则历史均速'),(2,4,'保存分段ETA、来源及预估费'),(2,1,'路线、预计时刻、费用及版本',True)],
exception='高德负责底图、搜索和导航参考，自主路网独立保留来源。无路径明确提示，无预测依据返回不可用。')
]

