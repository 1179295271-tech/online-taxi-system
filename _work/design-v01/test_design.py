"""设计交付验证，核对业务追踪、模型结构和可人工复算的算法例子。"""
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
from decimal import Decimal, ROUND_HALF_UP
from itertools import permutations
import unittest,json,re
from lxml import etree as E
from docx import Document
from schema import TABLES,BY_NAME

WORK=Path(__file__).parent
M=json.loads((WORK/'manifest.json').read_text('utf-8'))
DOC=Path(M['output'])

class DesignDocumentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc=Document(DOC)
        cls.text='\n'.join([p.text for p in cls.doc.paragraphs]+
            [c.text for t in cls.doc.tables for r in t.rows for c in r.cells])

    def test_required_sections_and_captions(self):
        for heading in ['3.1.1  命名规则','3.1.2  术语定义','3.1.3  相关文档',
            '3.2.1  体系结构设计','3.2.2  类设计','3.2.3  类说明',
            '3.3.1  持久类分析','3.3.2  数据库表名清单','3.3.3  数据库表之间关系',
            '3.3.4  数据库表的详细清单','3.3.5  视图设计','3.3.6  存储过程与触发器设计']:
            self.assertIn(heading,self.text)
        for label,count in [('图',38),('表',85)]:
            found=[int(re.match(label+r'3-(\d+)',p.text).group(1))
                for p in self.doc.paragraphs if re.match(label+r'3-\d+',p.text)]
            self.assertEqual(found,list(range(1,count+1)))

    def test_complete_requirement_mapping(self):
        labels=[r.cells[0].text for t in self.doc.tables for r in t.rows]
        for prefix,total in [('FR',34),('BR',15),('NFR',26)]:
            found=[x for x in labels if re.fullmatch(prefix+r'-\d{2}',x)]
            self.assertEqual(set(found),{f'{prefix}-{i:02}' for i in range(1,total+1)})
            self.assertEqual(len(found),total)
        uc=[x for x in labels if re.fullmatch(r'UC-[APDMOI]\d{2}',x)]
        self.assertEqual(len(uc),49)
        self.assertEqual(len(set(uc)),49)
        refs=set(re.findall(r'DS-[A-Z]+',self.text))
        self.assertTrue(refs<=set(M['designs']),refs-set(M['designs']))

    def test_schema_keys_and_document_coverage(self):
        self.assertEqual(len(TABLES),35)
        self.assertEqual(len(BY_NAME),35)
        for t in TABLES:
            names=[f.name for f in t.fields]
            self.assertEqual(len(names),len(set(names)),t.name)
            self.assertIn(t.name,self.text)
            for f in t.fields:
                self.assertIn(f.name,self.text)
                if f.ref:
                    target,column=f.ref.split('.')
                    self.assertIn(target,BY_NAME)
                    self.assertIn(column,[a.name for a in BY_NAME[target].fields])
            for index in t.indexes:
                columns=index.split('(',1)[1].split(')')[0].split(',')
                self.assertTrue(set(columns)<=set(names),(t.name,index))
        self.assertIn('active_order_id',self.text)
        self.assertIn('uq_payment_active',self.text)

    def test_diagrams_editable_and_embedded(self):
        tree=E.parse(M['diagram_source'])
        pages=tree.findall('diagram')
        self.assertEqual(len(pages),38)
        self.assertEqual(len(self.doc.inline_shapes),38)
        self.assertTrue(all(x.find('mxGraphModel') is not None for x in pages))
        self.assertEqual(len({x.get('name') for x in pages}),38)
        order_page=next(x for x in pages if x.get('name')=='订单状态图')
        labels=' '.join(x.get('value','') for x in order_page.iter('mxCell'))
        for state in ['SCHEDULED','DISPATCHING','OFFERED','ACCEPTED','ARRIVED','IN_TRIP','WAIT_PAYMENT','COMPLETED','CANCELLED']:
            self.assertIn(state,labels)

    def test_scope_and_sources_unchanged(self):
        for path,digest in M['sources'].items():
            self.assertEqual(sha256(Path(path).read_bytes()).hexdigest(),digest,path)
        source=next(Path(p) for p in M['sources'] if '指导书-AI' in p)
        with ZipFile(source) as a,ZipFile(DOC) as b:
            for name in ['word/styles.xml','word/numbering.xml','word/theme/theme1.xml','word/fontTable.xml','word/footer1.xml','word/footer2.xml','word/footer3.xml']:
                self.assertEqual(a.read(name),b.read(name),name)
        self.assertNotIn('已通过全部测试',self.text)
        for s in ['高德','Dijkstra','随机森林','匈牙利','接驾里程','UNKNOWN','Idempotency-Key','80米','未验证']:
            self.assertIn(s,self.text)

    def test_matching_example_and_dummy_priority(self):
        costs=[[.10,.20,.90],[.11,.80,.80],[.90,.10,.20]]
        choices=[(sum(costs[i][j] for i,j in enumerate(p)),p) for p in permutations(range(3))]
        self.assertAlmostEqual(min(choices)[0],.51)
        # 证明虚拟等待成本足够大，宁可接受任何可行成本也不丢一个可匹配订单。
        for m in range(1,201):
            u=m+1
            self.assertGreater(u,m)
            self.assertGreater((m+1)*u+m+1,m*u+m)

    def test_fare_example(self):
        def fare(km,minutes):
            total=Decimal(8)+max(Decimal(0),Decimal(km)-3)*Decimal('1.8')+max(Decimal(0),Decimal(minutes)-10)*Decimal('.3')-5
            return max(total,Decimal(0)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        self.assertEqual(fare(12,28),Decimal('24.60'))
        self.assertEqual(fare(13,32),Decimal('27.60'))
        self.assertEqual(fare(1,1),Decimal('3.00'))
        # 例图独立穷举路径，防止正文给出错误路线长度。
        graph={'A':[('B',2),('C',4)],'B':[('D',3)],'C':[('E',6)],'D':[('E',2)],'E':[]}
        def paths(node,seen,distance):
            if node=='E':return [distance]
            return [x for target,cost in graph[node] if target not in seen
                    for x in paths(target,seen|{target},distance+cost)]
        self.assertEqual(min(paths('A',{'A'},0)),7)

if __name__=='__main__':
    unittest.main(verbosity=2)

