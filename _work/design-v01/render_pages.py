from pathlib import Path
import pypdfium2 as pdf
from PIL import Image,ImageDraw
import json
w=Path(__file__).parent
r=w/'render'
d=pdf.PdfDocument(r/'review.pdf')
pages=[]
for i,p in enumerate(d):
    txt=p.get_textpage().get_text_range()
    im=p.render(scale=1.55).to_pil().convert('RGB')
    im.save(r/f'page-{i+1:03}.png')
    thumb=im.copy();thumb.thumbnail((350,500))
    if i%12==0:sheet=Image.new('RGB',(4*365,3*520),'#bbbbbb')
    x=i%4*365;y=i%12//4*520
    sheet.paste(thumb,(x,y+18));ImageDraw.Draw(sheet).text((x+3,y+1),str(i+1),'black')
    if i%12==11 or i==len(d)-1:sheet.save(r/f'sheet-{i//12:02}.png')
    pages.append({'page':i+1,'chars':len(txt),'text':txt})
(r/'pages.json').write_text(json.dumps(pages,ensure_ascii=False,indent=2),encoding='utf-8')
print('PAGE COUNT',len(d))
print('sparse',[(p['page'],p['chars'],p['text'][:30]) for p in pages if p['chars']<65])

