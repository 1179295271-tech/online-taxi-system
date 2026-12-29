# 章节在共享的文档构建环境中顺序执行。
for filename in ('section2.py','section3.py','section4.py','section5.py','section6.py','section7.py','section8.py'):
    code=(WORK/filename).read_text('utf-8')
    if filename in ('section2.py','section5.py'):
        code=re.sub(r'(?<!\\)\b[a-z]+[A-Z][A-Za-z0-9]*\b',lambda m:re.sub(r'([a-z0-9])([A-Z])',r'\1_\2',m.group()).lower(),code)
    exec(compile(code,str(WORK/filename),'exec'))

doc.core_properties.title='基于人工智能的网约车预约管理系统 设计规格说明书'
doc.core_properties.subject='依据2026秋指导书及需求V0.5，V0.1设计评审稿'
doc.core_properties.author='四人项目组'
doc.core_properties.last_modified_by='四人项目组'
doc.core_properties.modified=datetime.datetime.now(datetime.timezone.utc)
doc.core_properties.revision=1
# 统一去除模板说明色，保留原始字体与页面格式。
for para_ in doc.paragraphs:
    for run in para_.runs:
        for color in list(run._r.findall('.//'+qn('w:color'))):
            color.set(qn('w:val'),'000000')
doc.save(FINAL)
# 保留指导书样式、编号及页脚等未编辑部件的原始字节。
generated=FINAL.read_bytes()
import io
editable={'word/document.xml','word/_rels/document.xml.rels','[Content_Types].xml','docProps/core.xml'}
with ZipFile(SRC) as source,ZipFile(io.BytesIO(generated)) as built,ZipFile(WORK/'packed.docx','w',compression=ZIP_DEFLATED) as merged:
    for name in source.namelist():
        merged.writestr(name,(built if name in editable else source).read(name))
    for name in set(built.namelist())-set(source.namelist()):
        merged.writestr(name,built.read(name))
FINAL.write_bytes((WORK/'packed.docx').read_bytes())
DRAWIO=OUT/'网约车预约管理系统_设计图集_V0.1.drawio'
save_drawio(DRAWIO)
manifest={
 'sources':sources,'output':str(FINAL),'diagram_source':str(DRAWIO),
 'tables':len(doc.tables),'schema_tables':len(TABLES),'fields':sum(len(t.fields) for t in TABLES),
 'headings':HEADINGS,'figures':FIGS,'designs':DESIGNS,
 'fr_count':len(FRS),'uc_count':len(UCS),
 'fr_map':FR_MAP,'nfr_map':NFR_MAP,
 'schema':[{ 'name':t.name, 'fields':[f.__dict__ for f in t.fields], 'indexes':t.indexes } for t in TABLES]
}
(WORK/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in manifest.items() if k in ['output','tables','schema_tables','fields','fr_count','uc_count']},ensure_ascii=False))
print('figures',len(FIGS))

