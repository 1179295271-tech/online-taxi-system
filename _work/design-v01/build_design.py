from pathlib import Path
from copy import deepcopy
from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256
from lxml import etree
import re,json,datetime,sys
from docx import Document
from docx.shared import Cm,Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from schema import TABLES, BY_NAME
from figures import Diagram,grid,seq,robust,classes,save_drawio,PAGES

WORK=Path(__file__).parent
ROOT=WORK.parents[1]
OUT=ROOT/'outputs'
SRC=Path('E:/软件工程实践/2026秋《软件设计与编程实践》实验指导书-AI.docx')
REQ=OUT/'网约车预约管理系统_需求规格说明书_V0.5.docx'
FINAL=OUT/'网约车预约管理系统_设计规格说明书_V0.1.docx'
sources={str(p):sha256(p.read_bytes()).hexdigest() for p in (SRC,REQ,Path('E:/软件小组/taren.docx'))}
original=Document(SRC)
patterns={i:deepcopy(original._element.body[i]) for i in [186,187,188,191,192,193,194,195,196,249,250,251,279,283]}
doc=Document(SRC)
body=doc._element.body
sect=deepcopy(body[-1])
for e in list(body):body.remove(e)
body.append(sect)
counts={'figure':0,'table':0}
HEADINGS=[]
FIGS=[]
DESIGNS={}
def clear(e):
    for tag in ['bookmarkStart','bookmarkEnd','commentRangeStart','commentRangeEnd','proofErr']:
        for x in list(e.iter(qn('w:'+tag))):x.getparent().remove(x)
    return e
def para(text='',kind='body',page=False,center=False):
    ix={'body':279,'h1':249,'h2':250,'h3':251,'caption':279}.get(kind,279)
    e=clear(deepcopy(patterns[ix]))
    rp=deepcopy(e.find('w:r/w:rPr',doc._element.nsmap))
    for ch in list(e):
        if ch.tag!=qn('w:pPr'):e.remove(ch)
    r=OxmlElement('w:r')
    if rp is not None:
        for x in list(rp.findall(qn('w:color'))):rp.remove(x)
        r.append(rp)
    t=OxmlElement('w:t');t.text=text;t.set(qn('xml:space'),'preserve');r.append(t);e.append(r)
    body.insert(len(body)-1,e)
    p=Paragraph(e,doc._body)
    if kind=='body':
        p.style=doc.styles['Normal']
        p.paragraph_format.line_spacing=1.35
        p.paragraph_format.space_after=Pt(4)
        p.paragraph_format.widow_control=True
        for run in p.runs:
            pr=run._r.get_or_add_rPr()
            for a in list(pr):pr.remove(a)
    if kind=='caption':
        p.paragraph_format.first_line_indent=Cm(0)
        p.paragraph_format.space_before=Pt(5)
        p.paragraph_format.space_after=Pt(5)
        p.paragraph_format.keep_with_next=False
        for r in p.runs:
            r.font.size=Pt(9);r._r.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'),'宋体')
        center=True
    if center:p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    if page:p.paragraph_format.page_break_before=True
    return p
def p(s):return para(s)
def h(s,l=2,page=False):
    a=para(s,'h'+str(l),page)
    HEADINGS.append(s)
    key='s'+str(len(HEADINGS))
    start=OxmlElement('w:bookmarkStart');start.set(qn('w:id'),str(len(HEADINGS)+100));start.set(qn('w:name'),key)
    end=OxmlElement('w:bookmarkEnd');end.set(qn('w:id'),str(len(HEADINGS)+100))
    a._p.insert(1,start);a._p.append(end)
    return a
def sub(s):
    a=p(s);a.paragraph_format.first_line_indent=Cm(0);a.paragraph_format.keep_with_next=True
    for r in a.runs:r.bold=True
    return a
def table(title,headers,rows,widths=None):
    counts['table']+=1
    cap=para(f'表3-{counts["table"]}  {title}','caption');cap.paragraph_format.keep_with_next=True
    t=doc.add_table(rows=1,cols=len(headers))
    pr=t._tbl.find(qn('w:tblPr'))
    t._tbl.remove(pr);t._tbl.insert(0,deepcopy(patterns[283].find(qn('w:tblPr'))))
    t.autofit=False
    widths=widths or [13.4/len(headers)]*len(headers)
    assert abs(sum(widths)-13.4)<.02,(title,sum(widths))
    for col,w in zip(t.columns,widths):col.width=Cm(w)
    for k,vals in enumerate([headers]+list(rows)):
        cs=t.rows[0].cells if k==0 else t.add_row().cells
        for c,v,w in zip(cs,vals,widths):
            c.width=Cm(w);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.TOP;c.text=str(v)
            mar=OxmlElement('w:tcMar')
            for side,value in [('top',30),('bottom',30),('left',55),('right',55)]:
                x=OxmlElement('w:'+side);x.set(qn('w:w'),str(value));x.set(qn('w:type'),'dxa');mar.append(x)
            c._tc.get_or_add_tcPr().append(mar)
            for pp in c.paragraphs:
                pp.paragraph_format.first_line_indent=Cm(0);pp.paragraph_format.line_spacing=1.05
                pp.paragraph_format.space_before=Pt(0);pp.paragraph_format.space_after=Pt(0)
                for r in pp.runs:
                    r.font.name='Times New Roman';r.font.size=Pt(9)
                    r._r.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'),'宋体')
                    r.bold=k==0
        cs[0]._tc.getparent().get_or_add_trPr().append(OxmlElement('w:cantSplit'))
    t.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
    for c in t.rows[0].cells:
        for pp in c.paragraphs:pp.paragraph_format.keep_with_next=True
    # 至少让表头与前两条数据同行，避免新表只在页尾留下一个字段。
    for rr in t.rows[1:3]:
        for cc in rr.cells:
            for pp in cc.paragraphs:pp.paragraph_format.keep_with_next=True
    if title=='设计初值及评审事项':
        for rr in t.rows[:-1]:
            for cc in rr.cells:
                for pp in cc.paragraphs:pp.paragraph_format.keep_with_next=True
    return t
def fig(d,caption,note=''):
    path=d.save();a=para('',center=True)
    a.paragraph_format.first_line_indent=Cm(0);a.paragraph_format.keep_with_next=True
    w=min(13.4,15.2*d.w/d.h)
    a.add_run().add_picture(str(path),width=Cm(w))
    counts['figure']+=1
    full=f'图3-{counts["figure"]}  {caption}'
    para(full,'caption')
    FIGS.append({'name':d.name,'caption':full,'width_cm':w})
    if note:p(note)
    return full
def design(id,title,requirements,bodytext):
    sub(id+'  '+title)
    p(bodytext);p('对应需求为'+requirements+'。')
    DESIGNS[id]={'title':title,'requirements':requirements}

# 封面沿用指导书排版。
for ix,text in [(186,'河北工业大学'),(187,'《软件设计与编程实践》'),(188,'基于人工智能的网约车预约管理系统\n设计规格说明书')]:
    e=clear(deepcopy(patterns[ix]));ts=list(e.iter(qn('w:t')))
    if ts:
        parts=text.split('\n')
        ts[0].text=parts[0]
        if len(parts)>1:
            run=ts[0].getparent()
            for value in parts[1:]:
                run.append(OxmlElement('w:br'))
                tt=OxmlElement('w:t');tt.text=value;run.append(tt)
        for t in ts[1:]:t.text=''
    body.insert(len(body)-1,e)
para('版本 V0.1  设计评审稿',center=True)
for ix,text in [(191,'专业：计算机科学与技术'),(192,'班级：____________________'),(193,'组长：________________（学号：____________）'),(194,'成员：________________（学号：____________）'),(194,'成员：________________（学号：____________）'),(194,'成员：________________（学号：____________）'),(195,'指导教师：________________'),(196,'完成时间：________________')]:
    e=clear(deepcopy(patterns[ix]));ts=list(e.iter(qn('w:t')));ts[0].text=text
    for t in ts[1:]:t.text=''
    body.insert(len(body)-1,e)

h('设计内容导读',1,page=True)
p('本说明书作为课程技术报告第3章，可与V0.5需求说明书配套使用。3.1—3.3遵循指导书附录的栏目，附录中重复的3.3.2顺延编号。3.4—3.8补充智能算法、接口、界面、安全可靠性和分工追踪。')
table('章节与阅读任务',['章节','设计内容','主要使用者'],[
['3.1','命名、术语及变更依据','全体成员'],
['3.2','架构对比、包图、组件图、部署图、对象协作和类说明','全体成员'],
['3.3','持久类、表结构、关系图、索引、视图及数据库程序','后端与数据库负责人'],
['3.4','派单、路网、ETA、计价与实验方案','算法与订单负责人'],
['3.5','统一API及外部服务契约','前后端联调人员'],
['3.6','三角色界面原型及交互','前端负责人'],
['3.7','认证、事务、异常恢复及性能方案','全体成员'],
['3.8','任务分配、需求追踪、评审检查','组长与测试负责人']],[1.2,9.3,2.9])
p('设计范围以需求编号为准。图中界面为原型，算法参数为初值，指标为验收目标。本稿尚未包含可运行系统的实测结论。')

h('3  设计规格说明书',1,page=True)
p('本系统面向乘客、司机、管理员，提供即时及预约叫车、智能派单、接驾送达、计费支付和运营管理。以V0.5需求规格说明书第2章为业务基线，采用面向对象方法细化分析类，并通过用例实现连接界面、服务、持久对象及测试场景。')
h('3.1  引言')
h('3.1.1  命名规则',3)
p('四名成员使用统一命名与单位约定。业务类采用英文单数名，中文名称用于报告和界面。Python局部变量、模块与方法使用snake_case，类使用PascalCase，常量使用UPPER_SNAKE_CASE。前端组件使用PascalCase，TypeScript属性使用camelCase，API与数据库使用snake_case。')
table('命名规则与单位',['对象','规则','示例'],[
['数据库对象','小写单数表名。主键id，外键以_id结尾','ride_order、passenger_id'],
['数据库约束','pk/uq/idx/fk前缀加对象语义','uq_order_no、idx_order_schedule'],
['视图与数据库程序','v_、sp_、trg_前缀','v_driver_income、sp_order_trace'],
['接口路径','/api/v1加复数资源名，业务命令有动作','/orders/{id}/accept'],
['时间','接口ISO 8601带时区。库内统一UTC，界面Asia/Shanghai','2026-12-28T08:00:00+08:00'],
['距离与时长','内部米和秒，界面公里和分钟','distance_m、duration_s'],
['金额','十进制字符串传输，数据库DECIMAL，人民币元','"24.60"'],
['版本与标识','数据、路网、模型和规则均有不可变版本','network-v1、eta-rf-v1']],[2.0,7.5,3.9])
p('禁止混用北京时间与UTC、GCJ-02与WGS84。全局配置通过Settings依赖传递，不使用可变全局对象保存订单或司机占用。共享只读路网和模型在进程启动时加载，更新采用版本切换。')
h('3.1.2  术语定义',3)
table('设计术语',['术语','含义'],[
['B/S','用户使用浏览器访问服务端。'],
['模块化单体','六个业务模块运行于同一后端部署单元，使用统一事务。'],
['BCE','Boundary、Control、Entity，分别表示交互边界、用例控制与业务实体。'],
['鲁棒图','表达用例中边界、控制、实体的职责协作，用于连接分析和设计。'],
['通信图','通过有编号的消息表示对象协作关系，又称协作图。'],
['ETA','Estimated Time of Arrival，包含分段时长和预计到达时刻。'],
['加权匈牙利算法','先构建综合成本矩阵，再求解一对一最小成本匹配。'],
['Dijkstra','求非负权有向图中从源节点到其他节点的最短路径。'],
['随机森林回归','组合多棵回归树预测行程时长。'],
['幂等与事务','同一业务请求重复执行不重复生效，同次本地变更全部成功或全部回滚。'],
['Outbox','把待通知事件与业务事实同事务保存，再异步发送。'],
['MAE与MAPE','分别度量分钟绝对误差和相对百分比误差。']],[3.1,10.3])
h('3.1.3  相关文档',3)
table('设计依据与变更影响',['文档','定位','变更影响'],[
['2026秋实验指导书-AI','各阶段要求、参考题目1、附录第3章','决定交付模型和格式'],
['需求规格说明书V0.5','FR-01—34、BR-01—15、NFR-01—26、UC及AC','业务变化须评审后同步本稿及测试'],
['taren.docx','设计规格说明书中的架构方案、BCE用例实现和数据库表格','参考组织方法，不引入航空业务'],
['本设计说明书及配套图集','本稿第3章及同名draw.io源','类名、表名和消息须一致'],
['后续OpenAPI、迁移脚本与测试报告','代码实现后形成的版本化交付物','接口、表结构或算法调整须回填设计']],[3.5,6.2,3.7])
p('引用定位采用文档名称和章节，内部追踪采用固定编号。设计评审后冻结版本，实施中的偏离以变更单说明影响范围，不以代码已经实现作为直接改变需求的理由。')

