exec(compile((WORK/'content.py').read_text('utf8'),str(WORK/'content.py'),'exec'))
doc.core_properties.title='基于人工智能的网约车预约管理系统 设计规格说明书'
doc.core_properties.subject='V0.2 精简修订稿，重要用例BCE设计'
doc.core_properties.modified=datetime.datetime.now(datetime.timezone.utc)
doc.core_properties.revision=2
# 新内容沿用正文黑色，模板蓝色提示不进入交付。
for pp in doc.paragraphs:
    for rr in pp.runs:
        for cc in rr._r.findall('.//'+qn('w:color')):cc.set(qn('w:val'),'000000')
doc.save(FINAL)
built=FINAL.read_bytes()
editable={'word/document.xml','word/_rels/document.xml.rels','[Content_Types].xml','docProps/core.xml'}
with ZipFile(SRC) as old,ZipFile(io.BytesIO(built)) as new,ZipFile(WORK/'packed.docx','w',compression=ZIP_DEFLATED) as merged:
    for name in old.namelist():merged.writestr(name,(new if name in editable else old).read(name))
    for name in set(new.namelist())-set(old.namelist()):merged.writestr(name,new.read(name))
FINAL.write_bytes((WORK/'packed.docx').read_bytes())
DRAWIO=OUT/'网约车预约管理系统_设计图集_V0.2.drawio'
save_drawio(DRAWIO)
m={'output':str(FINAL),'drawio':str(DRAWIO),'tables':counts['table'],'figures':FIGS,
   'cases':[{'module':c['module'],'title':c['title'],'uc':c['id']} for c in CASES],
   'schema':schema_manifest,'fields':sum(len(t.fields) for t in TABLES),
   'headings':HEADINGS}
(WORK/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({'output':str(FINAL),'tables':counts['table'],'figures':len(FIGS),'cases':len(CASES)},ensure_ascii=False))

