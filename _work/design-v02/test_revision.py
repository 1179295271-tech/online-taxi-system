from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
from lxml import etree as E
from docx import Document
from docx.oxml.ns import qn
import json,re,unittest
W=Path(__file__).parent
M=json.loads((W/'manifest.json').read_text('utf8'))
class RevisionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc=Document(M['output'])
        cls.text='\n'.join([p.text for p in cls.doc.paragraphs]+
            [c.text for t in cls.doc.tables for r in t.rows for c in r.cells])
    def test_sources_unchanged(self):
        for p,digest in json.loads((W/'baseline.json').read_text('utf8')).items():
            self.assertEqual(sha256(Path(p).read_bytes()).hexdigest(),digest)
    def test_selected_use_cases_and_pairing(self):
        self.assertEqual(len(M['cases']),8)
        robust=[f for f in M['figures'] if f['name'].startswith('鲁棒图-')]
        sequence=[f for f in M['figures'] if f['name'].startswith('序列图-')]
        self.assertEqual(len(robust),8)
        self.assertEqual(len(sequence),8)
        for c in M['cases']:
            pair=[f for f in M['figures'] if f['name'] in ['鲁棒图-'+c['title'],'序列图-'+c['title']]]
            self.assertEqual(len(pair),2)
            self.assertTrue(all(f['module']==c['module'] for f in pair))
        self.assertFalse(any('类图' in f['name'] or '通信图' in f['name'] for f in M['figures']))
    def test_pairs_inside_subsystems(self):
        module=''
        found={}
        for p in self.doc.paragraphs:
            if p.text.startswith(('（一）','（二）','（三）','（四）','（五）','（六）')):
                module=p.text
            if re.match(r'图3-\d+',p.text) and ('鲁棒图' in p.text or '序列图' in p.text):
                found[p.text]=module
        for f in M['figures']:
            if not f['name'].startswith(('鲁棒图-','序列图-')):continue
            expected={'SS-A':'账户','SS-P':'乘客','SS-D':'司机业务','SS-M':'平台','SS-O':'订单与支付','SS-I':'智能'}[f['module']]
            self.assertIn(expected,found[f['caption']])
    def test_no_class_figures_or_exhaustive_traces(self):
        for forbidden in ['核心业务序列图集中展示','全部功能需求追踪','全部用例设计分配','全部质量需求追踪','软件设计类图']:
            self.assertNotIn(forbidden,self.text)
        old=Document(next((W.parents[1]/'outputs').glob('[!~]*设计规格*V0.1.docx')))
        new_len=len(self.text)
        old_len=len('\n'.join([p.text for p in old.paragraphs]+[c.text for t in old.tables for r in t.rows for c in r.cells]))
        self.assertLess(new_len,old_len*.72)
        self.assertLess(len(self.doc.tables),len(old.tables)*.7)
    def test_required_structure_and_schema(self):
        for h in ['3.1.1  命名规则','3.1.2  术语定义','3.1.3  相关文档','3.2.1  体系结构设计',
            '3.2.2  类设计与重要用例实现','3.2.3  类说明','3.3.1  持久类分析',
            '3.3.2  数据库表名清单','3.3.3  数据库表之间关系','3.3.4  数据库表的详细清单',
            '3.3.5  视图设计','3.3.6  存储过程与触发器设计']:
            self.assertIn(h,self.text)
        self.assertEqual(len(M['schema']),35)
        self.assertEqual(M['fields'],311)
        for t in M['schema']:
            self.assertIn(t['table'],self.text)
            for name in t['fields']:self.assertIn(name,self.text)
    def test_figures_and_captions(self):
        self.assertEqual(len(self.doc.inline_shapes),22)
        self.assertEqual(len(E.parse(M['drawio']).findall('diagram')),22)
        for label,total in [('图',22),('表',46)]:
            numbers=[int(re.match(label+r'3-(\d+)',p.text).group(1)) for p in self.doc.paragraphs if re.match(label+r'3-\d+',p.text)]
            self.assertEqual(numbers,list(range(1,total+1)))
    def test_layout_and_fare(self):
        for t in self.doc.tables:
            self.assertIsNotNone(t.rows[0]._tr.find(qn('w:trPr')+'/'+qn('w:tblHeader')))
        self.assertIn('24.60',self.text)
        self.assertIn('27.60',self.text)
        self.assertIn('UNKNOWN',self.text)
        self.assertIn('Dijkstra',self.text)
        self.assertIn('随机森林',self.text)
if __name__=='__main__':unittest.main(verbosity=2)

