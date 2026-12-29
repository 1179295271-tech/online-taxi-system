"""用同一图元生成Word插图及可编辑draw.io图集。"""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from lxml import etree as E
import math,textwrap,html

WORK=Path(__file__).parent
IMAGES=WORK/'images'
IMAGES.mkdir(exist_ok=True)
PAGES=[]
FONT='C:/Windows/Fonts/simsun.ttc'
BOLD='C:/Windows/Fonts/simhei.ttf'

def wrap(s,width,size):
    lines=[]
    for raw in str(s).split('\n'):
        current=''
        for ch in raw:
            trial=current+ch
            if ImageFont.truetype(FONT,size).getlength(trial)>width and current:
                lines.append(current);current=ch
            else:current=trial
        lines.append(current)
    return '\n'.join(lines)

class Diagram:
    def __init__(self,name,w=1000,h=680):
        self.name,self.w,self.h=name,w,h
        self.ops=[]
        PAGES.append(self)
    def rect(self,x,y,w,h,label='',size=22,kind='box',fill='white',bold=False):
        self.ops.append(dict(op='rect',x=x,y=y,w=w,h=h,label=label,size=size,kind=kind,fill=fill,bold=bold))
        return self
    def text(self,x,y,w,h,label,size=22,bold=False):
        return self.rect(x,y,w,h,label,size,'text','none',bold)
    def line(self,x1,y1,x2,y2,label='',dashed=False,arrow=True,size=20):
        self.ops.append(dict(op='line',x1=x1,y1=y1,x2=x2,y2=y2,label=label,dashed=dashed,arrow=arrow,size=size))
        return self
    def save(self):
        scale=2
        im=Image.new('RGB',(self.w*scale,self.h*scale),'white')
        dr=ImageDraw.Draw(im)
        for o in self.ops:
            def xy(v):return round(v*scale)
            if o['op']=='rect':
                box=tuple(xy(o[k]) for k in ('x','y'))+tuple(xy(o[k]+o[j]) for k,j in [('x','w'),('y','h')])
                fill=None if o['fill']=='none' else o['fill']
                if o['kind'] not in ['text']:
                    if o['kind']=='state':dr.rounded_rectangle(box,radius=18,outline='black',fill=fill,width=3)
                    elif o['kind']=='end':dr.ellipse(box,outline='black',fill=fill,width=4)
                    else:dr.rectangle(box,outline='black',fill=fill,width=3)
                label=wrap(o['label'],o['w']-14,o['size'])
                if label:
                    font=ImageFont.truetype(BOLD if o['bold'] else FONT,o['size']*scale)
                    dr.multiline_text((xy(o['x']+o['w']/2),xy(o['y']+o['h']/2)),label,font=font,fill='black',anchor='mm',align='center',spacing=6)
            else:
                x1,y1,x2,y2=[xy(o[k]) for k in ['x1','y1','x2','y2']]
                if o['dashed']:
                    length=math.hypot(x2-x1,y2-y1)
                    for a in range(0,int(length),18):
                        f1=a/max(length,1);f2=min(a+9,length)/max(length,1)
                        dr.line((x1+(x2-x1)*f1,y1+(y2-y1)*f1,x1+(x2-x1)*f2,y1+(y2-y1)*f2),fill='#555555',width=2)
                else:dr.line((x1,y1,x2,y2),fill='black',width=3)
                if o['arrow']:
                    angle=math.atan2(y2-y1,x2-x1);r=16
                    dr.polygon([(x2,y2),(x2-r*math.cos(angle-.4),y2-r*math.sin(angle-.4)),(x2-r*math.cos(angle+.4),y2-r*math.sin(angle+.4))],fill='black')
                if o['label']:
                    label=wrap(o['label'],max(150,abs(o['x2']-o['x1'])-15),o['size'])
                    font=ImageFont.truetype(FONT,o['size']*scale)
                    cx=(x1+x2)/2;cy=(y1+y2)/2-20
                    measure=dr.multiline_textbbox((0,0),label,font=font,anchor='mm',align='center',spacing=4)
                    cy=(y1+y2)/2-(measure[3]-measure[1])/2-12
                    bb=dr.multiline_textbbox((cx,cy),label,font=font,anchor='mm',align='center')
                    dr.rectangle((bb[0]-4,bb[1]-3,bb[2]+4,bb[3]+3),fill='white')
                    dr.multiline_text((cx,cy),label,font=font,fill='black',anchor='mm',align='center',spacing=4)
        path=IMAGES/(self.name+'.png');im.save(path)
        return path

def grid(name,labels,links,ncols=3,cellw=290,cellh=160,notes=''):
    nrows=math.ceil(len(labels)/ncols)
    d=Diagram(name,1000,90+nrows*(cellh+65)+60)
    pos=[]
    for i,label in enumerate(labels):
        x=25+(i%ncols)*330;y=35+(i//ncols)*(cellh+65)
        d.rect(x,y,cellw,cellh,label,size=22)
        pos.append((x,y,cellw,cellh))
    for a,b,lab in links:
        x,y,w,h=pos[a];xx,yy,ww,hh=pos[b]
        if a//ncols==b//ncols:
            d.line(x+w,y+h/2,xx,yy+hh/2,lab,size=18)
        else:
            d.line(x+w/2,y+h,xx+ww/2,yy,lab,size=18)
    if notes:d.text(20,d.h-62,960,52,notes,20)
    return d

def seq(name,participants,messages,notes=''):
    # 每条消息(a,b,文字,可选返回标记)
    gap=74;head=155
    d=Diagram(name,1000,head+len(messages)*gap+100)
    xs=[110+i*(780/(len(participants)-1)) for i in range(len(participants))]
    for i,(label,x) in enumerate(zip(participants,xs)):
        d.rect(x-90,8,180,78,label,size=20)
        d.line(x,86,x,d.h-70,dashed=True,arrow=False)
    for k,item in enumerate(messages):
        a,b,label,*ret=item;y=head+k*gap
        if a==b:
            x=xs[a];d.line(x,y,x+60,y,arrow=False);d.line(x+60,y,x+60,y+28,arrow=False)
            d.line(x+60,y+28,x,y+28,str(k+1)+' '+label,size=18)
        else:
            d.rect(xs[b]-5,y-7,10,35,'',kind='box',fill='#eeeeee')
            d.line(xs[a],y,xs[b],y,f'{k+1} {label}',dashed=bool(ret and ret[0]),size=21)
    if notes:d.text(15,d.h-60,970,50,notes,20)
    return d

def robust(name,actor,boundary,controls,entities):
    d=Diagram(name,1000,680)
    d.rect(20,265,145,105,'«actor»\n'+actor,size=24)
    d.rect(220,245,210,145,'«boundary»\n'+boundary,size=23)
    d.line(165,315,220,315,'操作',size=19)
    for i,c in enumerate(controls):
        y=40+i*200
        d.rect(490,y,210,135,'«control»\n'+c,size=22)
        d.line(430,310,490,y+65)
    for i,e in enumerate(entities):
        y=25+i*155
        d.rect(775,y,205,115,'«entity»\n'+e,size=21)
        origin=min(i,len(controls)-1)
        d.line(700,105+origin*200,775,y+55)
    return d

def classes(name,groups,links):
    d=Diagram(name,1000,740)
    positions=[]
    for i,(title,attrs,methods) in enumerate(groups):
        x=10+i%3*333;y=15+i//3*355
        d.rect(x,y,310,270)
        d.text(x+3,y,304,58,title,22,True)
        d.line(x,y+58,x+310,y+58,arrow=False)
        d.text(x+5,y+62,300,108,'\n'.join(attrs),20)
        d.line(x,y+177,x+310,y+177,arrow=False)
        d.text(x+5,y+180,300,85,'\n'.join(methods),20)
        positions.append((x,y))
    for a,b,lab in links:
        x,y=positions[a];xx,yy=positions[b]
        if a//3==b//3:d.line(x+310,y+135,xx,yy+135,lab,size=18)
        else:d.line(x+155,y+270,xx+155,yy,lab,size=18)
    return d

def save_drawio(path):
    root=E.Element('mxfile',host='app.diagrams.net',type='device')
    for p in PAGES:
        dia=E.SubElement(root,'diagram',name=p.name)
        model=E.SubElement(dia,'mxGraphModel',dx=str(p.w),dy=str(p.h),grid='1',page='1',pageWidth=str(p.w),pageHeight=str(p.h))
        tree=E.SubElement(model,'root')
        E.SubElement(tree,'mxCell',id='0');E.SubElement(tree,'mxCell',id='1',parent='0')
        for i,o in enumerate(p.ops):
            if o['op']=='rect':
                style='whiteSpace=wrap;html=0;fontFamily=SimSun;fontSize='+str(o['size'])+';strokeColor=#000000;fillColor='+o['fill']+';'
                if o['kind']=='text':style+='strokeColor=none;'
                if o['kind']=='state':style+='rounded=1;'
                if o['kind']=='end':style+='ellipse;'
                if o['bold']:style+='fontStyle=1;'
                node=E.SubElement(tree,'mxCell',id=str(i+2),value=o['label'],style=style,vertex='1',parent='1')
                E.SubElement(node,'mxGeometry',x=str(o['x']),y=str(o['y']),width=str(o['w']),height=str(o['h']),**{'as':'geometry'})
            else:
                style='endArrow='+('classic' if o['arrow'] else 'none')+';html=0;fontFamily=SimSun;fontSize='+str(o['size'])+';labelBackgroundColor=#ffffff;'
                if o['dashed']:style+='dashed=1;'
                node=E.SubElement(tree,'mxCell',id=str(i+2),value=o['label'],style=style,edge='1',parent='1')
                geo=E.SubElement(node,'mxGeometry',relative='1',**{'as':'geometry'})
                E.SubElement(geo,'mxPoint',x=str(o['x1']),y=str(o['y1']),**{'as':'sourcePoint'})
                E.SubElement(geo,'mxPoint',x=str(o['x2']),y=str(o['y2']),**{'as':'targetPoint'})
    E.ElementTree(root).write(str(path),xml_declaration=True,encoding='UTF-8',pretty_print=True)

