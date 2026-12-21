"""只渲染雷达画布中的元素，测试窗口不显示，禁止读屏。"""
import os,sys,runpy,tempfile,io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from PIL import Image,ImageDraw,ImageFont
from functools import lru_cache
sys.path.insert(0,'outputs')
from quests import QIDS
from locator import Fix
from desk import GROUPS

@lru_cache(None)
def font(sz,bold):
    return ImageFont.truetype('C:/Windows/Fonts/msyh'+('bd' if bold else '')+'.ttc',sz)

def preview(r,name):
    c=r.cv
    im=Image.new('RGB',(int(c['width']),int(c['height'])),c['bg'])
    d=ImageDraw.Draw(im)
    for i in c.find_all():
        def get(k):
            return c.itemcget(i,k) or None
        t=c.type(i)
        v=c.coords(i)
        if t=='image':
            pic=Image.open(io.BytesIO(c.tk.call(get('image'),'data','-format','png'))).convert('RGBA')
            im.paste(pic,c.bbox(i)[:2],pic)
        elif t=='text':
            values=c.tk.splitlist(get('font'))
            f=font(abs(int(values[1])),values[-1]=='bold')
            anchor={'center':'mm','w':'lm','e':'rm'}[get('anchor')]
            d.text(tuple(v),get('text'),get('fill'),font=f,anchor=anchor)
        elif t=='polygon':
            if get('smooth')=='true' and len(v)==24:
                d.rounded_rectangle(c.bbox(i),8,get('fill'))
            else:
                d.polygon(v,get('fill'),get('outline'))
        elif t=='line':
            d.line(v,get('fill'),width=max(1,round(float(get('width')))))
        elif t in ('oval','rectangle'):
            func=d.ellipse if t=='oval' else d.rectangle
            func(v,get('fill'),get('outline'),width=max(1,round(float(get('width')))))
    im.save('work/desk_'+name+'.png')

def create():
    Radar=runpy.run_path('outputs/radar.pyw')['Radar']
    g=Radar.__init__.__globals__
    g['PID']=os.getpid()
    tmp=tempfile.TemporaryDirectory(dir='work')
    folder=Path(tmp.name)
    g['SAVE']=folder/'progress.json'
    g['AUTO']=folder/'inferred.json'
    g['capture']=Mock(side_effect=AssertionError('screen capture'))
    root=g['tk'].Tk()
    root.withdraw()
    r=Radar(root)
    return r,g,tmp

if __name__=='__main__':
    r,g,tmp=create()
    def click(x,y):
        r.press(SimpleNamespace(x=x*r.scale,y=y*r.scale))
    def save(name):
        r.render()
        if name in sys.argv:
            preview(r,name)
    r.scale=1.35
    r.manual_scale=r.scale
    save('home')
    r.ui.expanded=True
    save('drawer')
    r.ui.chests()
    save('locate')
    r.manual(Fix(1704,554,284,.736))
    save('near')
    r.ui.layer(True)
    save('floor')
    r.manual(None)
    r.ui.tasks()
    save('book')
    r.book.show(QIDS['AT0601'])
    save('card')
    r.ui.page='首页'
    r.ui.filters()
    save('filter')
    r.ui.page='首页'
    r.ui.settings()
    save('settings')
    g['capture'].assert_not_called()
    r.root.destroy()
    tmp.cleanup()
