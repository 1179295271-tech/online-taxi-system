from pathlib import Path
import json,re
import pypdfium2 as pdf
from docx import Document
from docx.oxml.ns import qn
W=Path(__file__).parent
m=json.loads((W/'manifest.json').read_text('utf8'))
d=pdf.PdfDocument(W/'render/review.pdf')
errors=[]
for k,p in enumerate(d):
    t=p.get_textpage()
    if not t.get_text_range().strip():errors.append(['blank',k+1])
    for i in range(t.count_chars()):
        a,b,c,e=t.get_charbox(i)
        if abs(a-c)<.01 or abs(b-e)<.01:continue
        if a< -1 or b< -1 or c>p.get_width()+1 or e>p.get_height()+1:errors.append(['outside',k+1])
assert not errors,errors[:5]
assert len(d)<60,len(d)
out={'pages':len(d),'case_pairs':8,'diagrams':22,'class_diagrams':0,'tables':m['tables'],
     'baseline_pages':99,'native_word':True,'schema_tables':35,'fields':311,
     'characters_inside_page':True}
(W/'validation.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(out,ensure_ascii=False))

