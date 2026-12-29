from decimal import Decimal as D
from hashlib import sha256
from itertools import permutations
import re
import pypdfium2 as pdf
from pypdf import PdfReader, PdfWriter
from revise import Document, HERE, OUT, file, locate, text

def images(d):
    ids=d.element.body.xpath('.//a:blip/@r:embed')
    return [sha256(d.part.related_parts[i].blob).digest() for i in ids]

def check_document():
    original, base, result = [Document(file(i)) for i in (1,2,3)]
    b, r = base.element.body, result.element.body
    assert sha256(file(2).read_bytes()).hexdigest()=='0514d80403e504fa45345496fef47bc1cdebbe5f2389f5107b0945dcd925b957'
    assert images(result)==images(base)+[images(original)[33],images(original)[32]]
    ids=r.xpath('.//wp:docPr/@id')
    assert len(ids)==len(set(ids))==24
    assert sorted(r.xpath('.//w:bookmarkStart/@w:id'))==sorted(r.xpath('.//w:bookmarkEnd/@w:id'))
    assert [p.xml for p in b[4:locate(b,'3.4  ')]]==[p.xml for p in r[4:locate(r,'3.4  ')]]
    def api(body):
        return [re.sub(r'^表3-\d+ ','',text(p)) for p in body[locate(body,'3.5  '):]]
    assert api(b)==api(r)
    assert len(result.tables)==65
    for prefix,n in [('图',24),('表',65)]:
        nums=[int(m[1]) for p in r if (m:=re.match(prefix+r'3-(\d+) ',text(p)))]
        assert nums==list(range(1,n+1))
    sec=[text(p) for p in r[locate(r,'3.4  '):locate(r,'3.5  ')]]
    assert [s[4] for s in sec if s.startswith('3.4.')]==list('123456')
    assert len([s for s in sec if s.startswith('（二）')])==3
    for s in ['pickup_allowed','Dijkstra','随机森林','PICKUP','0.51','24.60','27.60','actual_distance_m','IN_TRIP','MAPE','未匹配','测试集']:
        assert s in ''.join(sec)
    print('Verified original graphics and chapters, captions, bookmarks, sections and interfaces.')

def check_examples():
    assert min(2+3+2,4+6)==7
    assert 168000/100/60==28
    assert 30*2000/10000+40*360/1800+15*(1-(4-1)/4)+15*18/120==20
    costs=[[10,20,90],[11,80,80],[90,10,20]]
    assert min((sum(costs[i][j] for i,j in enumerate(p)),p) for p in permutations(range(3)))==(51,(1,0,2))
    assert sum(costs[i][i] for i in range(3))==110
    def fare(km,minutes):
        return 8+max(km-3,0)*D('1.80')+max(minutes-10,0)*D('.30')-5
    assert (fare(12,28),fare(13,32))==(D('24.60'),D('27.60'))
    print('Verified shortest path, ETA, matching and billing examples.')

def review():
    path=HERE/'render/review.pdf'
    d=pdf.PdfDocument(path)
    pages=[]
    for n,page in enumerate(d):
        tp=page.get_textpage()
        s=re.sub(r'\s+','',tp.get_text_range())
        assert len(s)>10,n+1
        for i in range(tp.count_chars()):
            x,y,u,v=tp.get_charbox(i)
            if abs(x-u)<.01 or abs(y-v)<.01:
                continue
            assert min(x,y)>=-1 and u<=page.get_width()+1 and v<=page.get_height()+1,(n+1,i)
        pages.append(s)
    start=next(i for i,s in enumerate(pages) if '3.4核心算法与业务控制' in s)
    end=next(i for i,s in enumerate(pages) if '3.5系统接口设计' in s)
    assert (start,end)==(46,57)
    src=PdfReader(path)
    out=PdfWriter()
    for p in src.pages[start:end]:
        out.add_page(p)
    dest=OUT/'网约车预约管理系统_第3.4节_核心算法与业务控制_V0.3.pdf'
    out.write(str(dest))
    assert len(PdfReader(dest).pages)==11
    print('Verified',len(d),'pages. Algorithm excerpt:',start+1,'to',end)

if __name__=='__main__':
    check_document()
    check_examples()
    review()
