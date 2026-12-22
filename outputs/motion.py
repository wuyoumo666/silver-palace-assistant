"""菜单切页只移动现有画布元素，不改变窗口焦点或透明度。"""
import time
from PIL import Image, ImageTk
from quests import KINDS

Rect = tuple[int,int,int,int]


def screen(r) -> tuple | None:
    ui,book = r.ui,r.book
    if r.play.hwnd or r.play.pending_game or r.compact:
        return None
    if ui.floating:
        return ('首页',) if ui.expanded else None
    if ui.page=='筛选':
        return ('筛选',ui.group)
    if ui.page=='手柄':
        return ('手柄',ui.input_tab)
    if ui.page=='记录':
        return ('记录',ui.record_kind,ui.record_page)
    if ui.page:
        return (ui.page,)
    if book.tab:
        return ('任务',book.tab,book.kind,book.page,book.current)
    if not r.live and not r.fix:
        return ('定位',)
    return ('地图',r.atlas.expanded,r.atlas.guide,r.atlas.entry_photo,r.atlas.zoom)


def region(old:tuple,new:tuple,width:int) -> tuple[Rect,int,int]:
    name = new[0]
    if name=='首页':
        return (10,68,374,322),0,-9
    if old[0]!=name and not {old[0],name}<= {'地图','任务'}:
        return (2,61,width-2,586),0,14
    if name=='筛选':
        return (193,119,605,468),0,10
    if name=='手柄':
        return (2,123,616,586),14 if new[1]=='键鼠' else -14,0
    if name=='记录':
        forward = new[1]=='其他' if old[1]!=new[1] else new[2]>old[2]
        return (2,116,616,526),14 if forward else -14,0
    if name=='任务' and old[0]==name:
        tabs = ('附近','分区','进度','任务卡')
        if old[1]!=new[1]:
            top = 44 if '任务卡' in (old[1],new[1]) else 82
            return (275,top,617,564),9 if tabs.index(new[1])>tabs.index(old[1]) else -9,0
        if old[2]!=new[2]:
            kinds = ('人物',*KINDS)
            return (275,118,617,564),9 if kinds.index(new[2])>kinds.index(old[2]) else -9,0
        if new[1]=='附近':
            return (275,149,617,504),9 if new[3]>old[3] else -9,0
    return (275,44,617,565),9,0


class PageMotion:
    def __init__(self,r):
        self.r = r
        self.view = self.job = self.shade = None
        self.dx = self.dy = 0
        self.thumb = None

    def cancel(self):
        if self.job is not None:
            if self.thumb:
                self.thumb[0] += self.offset
            self.r.root.after_cancel(self.job)
            self.job = None
        self.shade = None
        self.dx = self.dy = 0

    def inside(self,x:float,y:float) -> bool:
        if self.job is None:
            return False
        a,b,c,d = self.bounds
        return a<=x<c and b<=y<d

    def local(self,x:int,y:int) -> tuple[float,float]:
        s = self.r.scale
        if self.inside(x/s,y/s):
            return (x-self.dx)/s,(y-self.dy)/s
        return x/s,y/s

    def ring(self,tag:str,box:tuple):
        if self.inside(box[0],box[1]):
            self.r.cv.addtag_withtag('incoming',tag)
            self.r.cv.move(tag,self.dx,self.dy)

    def present(self,navigate:bool):
        r,cv = self.r,self.r.cv
        old,self.view = self.view,screen(r)
        previous = self.thumb
        self.thumb = cv.coords('thumb') if cv.find_withtag('thumb') else None
        if not (navigate and old and self.view and old!=self.view and cv.winfo_ismapped()):
            return
        self.bounds,x,y = region(old,self.view,round(int(cv['width'])/r.scale))
        a,b,c,d = map(r.p,self.bounds)
        if c<=a or d<=b:
            return
        cv.addtag_enclosed('incoming',a,b,c,d)
        self.travel = r.p(x),r.p(y)
        self.shift = 0
        if previous and self.thumb and old[0]==self.view[0]:
            self.shift = round(previous[0]-self.thumb[0])
        self.offset = 0
        self.duration = .19 if old[0]!=self.view[0] else .16
        # 大面积半透明叠加在高分屏上会拖慢重绘，保留位移和选项滑动。
        if (c - a) * (d - b) <= 720_000:
            pal = self.r.pal
            self.tint = pal['side'] if self.bounds[0]==275 else pal['bg']
            w = (c-a)//8
            self.shade = ImageTk.PhotoImage('RGBA',(w,d-b))
            for i in range(8):
                cv.create_image(a+i*w,b,image=self.shade,anchor='nw',tags='veil')
            if cv.find_withtag('chrome'):
                cv.tag_raise('chrome')
        self.start = time.perf_counter()
        self.step()

    def step(self):
        cv = self.r.cv
        now = time.perf_counter()
        t = min(1.,(now-self.start)/self.duration)
        remaining = (1-t)**3 * (1+3*t)
        x,y = (round(n*remaining) for n in self.travel)
        if (x,y) != (self.dx,self.dy):
            cv.move('incoming',x-self.dx,y-self.dy)
            self.dx,self.dy = x,y
        offset = round(self.shift*remaining)
        if self.shift and offset!=self.offset:
            cv.move('thumb',offset-self.offset,0)
            self.offset = offset
        if self.shade:
            alpha = round(142*(1-t)**3)
            if alpha>3:
                im = Image.new('RGBA',(self.shade.width(),self.shade.height()),self.tint)
                im.putalpha(alpha)
                self.shade.paste(im)
            else:
                cv.delete('veil')
                self.shade = None
        if t<1:
            delay = max(1,round(10-1000*(time.perf_counter()-now)))
            self.job = self.r.root.after(delay,self.step)
        else:
            cv.dtag('incoming','incoming')
            self.job = None
