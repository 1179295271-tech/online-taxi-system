"""Use the edited V0.2 as the master. Import the original Word algorithm blocks."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import re
from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / 'outputs'
def file(v):
    return OUT / f'网约车预约管理系统_设计规格说明书_V0.{v}.docx'

def text(p):
    return ''.join(p.xpath('.//w:t/text()'))

def locate(body, prefix):
    return next(i for i,p in enumerate(body) if text(p).startswith(prefix))

def replace(p, s):
    ts = p.xpath('.//w:t')
    ts[0].text = s
    for t in ts[1:]:
        t.text = ''
    return p

def build():
    old, doc = Document(file(1)), Document(file(2))
    b = doc.element.body
    start, end = locate(b,'3.4  '), locate(b,'3.5  ')
    assert text(b[end]) == '3.5  系统接口设计'
    source = old.element.body
    a = list(source)[locate(source,'3.4  '):locate(source,'3.5  ')]
    assert len(a) == 73 and text(a[25]).startswith('3.4.2') and text(a[55]).startswith('3.4.4')
    replace(b[locate(b,'版本 V0.2')], '版本 V0.3  算法详述稿')
    doc.core_properties.subject = 'V0.3 核心算法与业务控制'
    # Retain the master chapter heading, transaction controls and cross-paragraph bookmark.
    controls = list(b)[end-2:end]
    assert text(controls[0]).startswith('同一事务完成')
    anchor = b[end]
    for node in list(b)[start+1:end]:
        b.remove(node)
    def put(p):
        anchor.addprevious(p)
        return p
    def clone(i):
        p=deepcopy(a[i])
        for mark in p.xpath('.//w:bookmarkStart|.//w:bookmarkEnd'):
            mark.getparent().remove(mark)
        for blip in p.xpath('.//a:blip'):
            key = qn('r:embed')
            data = old.part.related_parts[blip.get(key)].blob
            rid, _ = doc.part.get_or_add_image(BytesIO(data))
            blip.set(key,rid)
        return p
    def add(i,s=None):
        p=clone(i)
        return put(replace(p,s) if s is not None else p)
    def copy_range(first,last):
        for i in range(first,last+1):
            add(i)
    def para(s):
        return add(27,s)
    def sub(s):
        return add(8,s)
    def heading(n,s):
        p=add(2,f'3.4.{n}  {s}')
        if n in (3,4,5):
            Paragraph(p,doc).paragraph_format.page_break_before=True
        return p
    para('一笔订单需要计算两段路线。报价时，从上车点到目的地的载客路线决定预估里程和时长。派单时，从每名候选司机到上车点的接驾路线决定匹配成本。乘客上车后，系统开始记录载客轨迹，结算时采用实际里程和时长。')
    heading(1,'地图选点与 Dijkstra 路径规划')
    add(26)
    para('高德地图 API 提供地址搜索、定位、坐标和导航参考。系统在独立区域路网上计算距离，地图服务不可用时可改选本地预设地点。')
    add(28)
    para('先校验服务区域，将高德返回的 GCJ-02 坐标与路网坐标统一。采用米制距离匹配节点，不能直接用经纬度差表示米数。')
    para('对起点和终点分别匹配。在同一路网版本内，筛选 pickup_allowed 为真的节点，按统一坐标系计算选点到各节点的地表距离，初始取 80 米内最近的节点。范围内没有可用节点时提示重选。若最近节点相距 32 米、次近节点相距 65 米，则先展示 32 米处的节点供确认。这段步行距离不计入车程。')
    copy_range(31,35)
    para('以公里为单位，设有向路段 A→B、A→C、B→D、C→E、D→E 的长度依次为 2、4、3、6、2。从 A 出发，先得到 B 为 2、C 为 4。经 B 将 D 更新为 5，经 C 得到 E 为 10，再经 D 将 E 改为 7。弹出 E 后沿前驱回溯，得到 A→B→D→E，全程 7 公里。')
    add(37)
    heading(2,'随机森林回归与分段 ETA 预测')
    copy_range(39,47)
    sub('（二）随机森林回归、部署及回退')
    para('每条样本的输入 x 由上表特征组成，标签 y 为该段实际经过的秒数。每棵树从训练集中有放回地抽样，在各节点比较候选特征的切分点，选择使左右子节点平方误差之和最小的切分。叶节点保存落入其中的训练样本时长均值。')
    para('预测时，将同一组特征送入全部 B 棵树。若第 b 棵树的输出为 f_b(x)，则预计秒数为 T(x)＝[f₁(x)＋…＋f_B(x)] / B。例如，100 棵树合计输出 168 000 秒，平均得到 1 680 秒，即预计载客 28 分钟。')
    Paragraph(add(49),doc).paragraph_format.page_break_before=True
    copy_range(50,53)
    add(54,'例如，司机在 08:00 出发接驾，预计接驾 6 分钟、载客 28 分钟，则预计 08:06 上车、08:34 送达。若乘客实际在 08:08 上车，系统以 08:08 重新构造载客段特征。若预测仍为 28 分钟，预计送达时刻更新为 08:36。')
    heading(3,'行程费用预估与下单')
    copy_range(56,58)
    para('设起步费为 F₀，包含 D₀ 公里和 T₀ 分钟，超出部分的单价分别为 P_d 元/公里和 P_t 元/分钟，优惠金额为 C。D 和 T 分别表示载客公里数和分钟数。')
    sub('里程费 F_d ＝ max(0, D − D₀) × P_d')
    sub('时长费 F_t ＝ max(0, T − T₀) × P_t')
    sub('应付额 F ＝ round_half_up(max(0, F₀ ＋ F_d ＋ F_t − C), 2)')
    add(60,'计算使用 Decimal。路径米数除以 1 000 得到公里数，预测秒数除以 60 得到分钟数，计算过程保留精度。仅将最终应付额四舍五入到分。若显示的分项之和与总额相差一分，账单单列舍入调整。')
    para('以 12 公里、28 分钟的载客路线为例，起步价 8 元含 3 公里和 10 分钟，超出部分每公里 1.80 元、每分钟 0.30 元，优惠 5 元。预估费用为 8＋9×1.80＋18×0.30－5＝24.60 元。')
    para('系统将路线、预测结果、计价和优惠版本及费用明细保存到 route_quote。乘客提交 quote_id 后，服务端复核报价归属、有效期、车型、路线和优惠。报价变化时由乘客重新确认。即时单建单后进入派单队列，预约单在约定出发前 15 分钟进入队列。')
    heading(4,'接驾成本与加权匈牙利派单')
    copy_range(3,9)
    para('对每名通过资格审核且车型相符的司机，以当前位置对应的路网节点为起点，以订单上车点为终点。用第 3.4.1 节的方法求接驾距离，再将业务段设为 PICKUP，按第 3.4.2 节预测接驾秒数。单行路上，反向路线的距离可能不同。')
    copy_range(10,11)
    para('可行组合的成本为 Cᵢⱼ＝0.30dᵢⱼ＋0.40tᵢⱼ＋0.15（1－rⱼ）＋0.15lⱼ，取值范围为 0 至 1。各批次使用同一版本的比例尺和初始权重。')
    add(13)
    para('以订单 A 和司机乙为例，接驾 2 000 米、预计 360 秒、评分 4.00，近 120 分钟已履约 18 分钟。归一化后 d＝0.20、t＝0.20、r＝0.75、l＝0.15。代入得 0.30×0.20＋0.40×0.20＋0.15×0.25＋0.15×0.15＝0.20，填入表 3-51 的 A 行、乙列。')
    copy_range(14,22)
    add(23,'按 A、B、C 顺序逐单选择剩余司机中的最低成本者，得到 A—甲、B—乙、C—丙，总成本为 0.10＋0.80＋0.20＝1.10。匈牙利算法将乙分给 A、甲分给 B、丙分给 C，总成本为 0.20＋0.11＋0.20＝0.51。A 的成本增加 0.10，B 的成本减少 0.69，整批减少 0.59。')
    add(24)
    para('求解结果先生成指派。司机在 30 秒内接受且复核通过后才占用订单并开始接驾。拒单或超时则重新排队，本轮排除已拒司机。即时单创建后 5 分钟、预约单约定出发后 10 分钟仍未接单时自动取消。')
    heading(5,'载客轨迹、实际计费与结算')
    sub('（一）计算实际载客里程和时长')
    para('司机到达上车点后，系统只更新位置。确认开始行程时记录 started_at，订单进入 IN_TRIP，累计载客里程从零开始。此后按订单号和 seq_no 对 trip_sample 去重，按采样顺序核对时间、道路连续性和累计里程。')
    para('模拟行程按实际经过的路段累加，真实采样按匹配到道路上的相邻位置计算行驶增量。若两点在同一有向路段上，取沿行驶方向的里程差。若跨越多个路段，则累加首段剩余长度、中间完整路段长度和末段已行驶长度。')
    para('结束行程时写入末次观测。实际里程取末次与起始累计米数之差，实际时长取 ended_at 与 started_at 之差。两者分别保存为 actual_distance_m 和 actual_duration_s。若轨迹缺失、里程跳变或时间倒退，暂停自动结算并建立核查工单。')
    sub('（二）按锁定版本结算')
    para('沿用上述订单。若载客采样的累计读数依次为 0、4 200、9 500、13 000 米，则实际载客里程为 13 公里。08:08 上车、08:40 结束，实际载客 32 分钟。接驾 6 分钟和上车前等候 2 分钟均不参与计价。将 13 公里和 32 分钟代入第 3.4.3 节的公式。')
    copy_range(61,62)
    add(63,'实际应付 8＋10×1.80＋22×0.30－5＝27.60 元。比预估多行驶 1 公里、用时多 4 分钟，差额为 1.80＋4×0.30＝3.00 元。重复结束请求返回原账单。加速演示以模拟业务时钟计算时长。')
    sub('（三）优惠、支付与并发控制')
    add(65)
    para('零元账单由服务端内部确认并留存记录。其余账单核实订单号、交易号和金额后，确认一次成功收款并记录一次司机收入。重复通知返回已有处理结果。订单完成后，乘客可评价一次。')
    put(controls[0])
    para(text(controls[1]).split('。',1)[1])
    Paragraph(heading(6,'算法验证与对比实验'), doc).paragraph_format.page_break_before = True
    copy_range(68,72)
    # In WPS the interface bookmark starts in the preceding paragraph.
    for mark in controls[1].xpath('./w:bookmarkStart'):
        anchor.getprevious().append(mark)
    counters={'表':43,'图':22}
    for p in list(b)[start+1:]:
        if p.tag != qn('w:p'):
            continue
        s=text(p)
        if re.match(r'^[表图]3-\d+ ',s):
            counters[s[0]]+=1
            replace(p,re.sub(r'^([表图])3-\d+',f'{s[0]}3-{counters[s[0]]}',s))
    assert counters=={'表':65,'图':24}
    doc.save(file(3))
    print(file(3))

if __name__ == '__main__':
    build()
