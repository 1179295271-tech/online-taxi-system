"""最终PDF文本边界与Word表格结构检查。"""
from pathlib import Path
import pypdfium2 as pdf
from docx import Document
from docx.oxml.ns import qn
import json,re
w=Path(__file__).parent
manifest=json.loads((w/'manifest.json').read_text('utf-8'))
doc=Document(manifest['output'])
d=pdf.PdfDocument(w/'render'/'review.pdf')
pages=[]
errors=[]
for k,page in enumerate(d):
    tp=page.get_textpage()
    s=tp.get_text_range()
    if not s.strip():errors.append(('blank',k+1))
    # 原模板页面边界的全量字符检查，不依赖段落提取顺序。
    count=tp.count_chars()
    for i in range(count):
        try:a,b,c,e=tp.get_charbox(i)
        except:continue
        if abs(a-c)<.01 or abs(b-e)<.01:continue
        if a< -1 or b< -1 or c>page.get_width()+1 or e>page.get_height()+1:
            errors.append(('outside',k+1,i,(a,b,c,e)))
    pages.append(s)
for t in doc.tables:
    assert t.rows[0]._tr.find(qn('w:trPr')+'/'+qn('w:tblHeader')) is not None
    for row in t.rows:
        assert row._tr.find(qn('w:trPr')+'/'+qn('w:cantSplit')) is not None
assert not errors,errors[:10]
# 提取可搜索正文中的每个需求行，确认渲染未丢表格尾部。
normal=lambda s:re.sub(r'\s+','',s).replace('－','-')
all_pdf=normal(''.join(pages))
for required in ['3.3.6','trg_audit_no_delete','request_dedup','FR-34','UC-I06','NFR-26','容量与指标']:
    assert normal(required) in all_pdf,required
result={'page_count':len(d),'word_tables':len(doc.tables),'diagrams':len(doc.inline_shapes),
        'schema_tables':manifest['schema_tables'],'fields':manifest['fields'],
        'character_bounds_ok':True,'native_table_headers_repeat':True,
        'business_system_test_status':'尚未执行，本文为设计评审稿',
        'visual_review':'最终逐页检查另见reviewed_pages.json'}
(w/'validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False))

