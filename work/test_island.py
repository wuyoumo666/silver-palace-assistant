"""仅在虚拟桌面之外绘制自己的透明窗口。定位、手柄和进度均使用测试数据。"""
import _tkinter
import ctypes as ct
import time
from statistics import median
from unittest.mock import patch
import win32api
import win32con as wc
import win32gui as gui
import win32process
from preview_ui import create
from locator import Fix
from capture import map_box, task_regions
from docking import place, snap
from guide import PASS_THROUGH, NO_ACTIVATE, _island_scale, compose
from island import HEAD_H, WIDTH, Island, activity_ring, font
from streets import tile


def docking():
    for x,y,w,h in ((0,0,854,480),(-1600,36,1366,768),(22,88,1920,1080),
                    (0,0,2560,1440),(0,0,3440,1440),(0,0,3840,2160)):
        frame = x,y,w,h
        s = min(w/1920,h/1080)
        for ratio in (.8,1.,1.2):
            with patch('capture._ratio',ratio),patch('capture._scale_key',(42,w,h)), \
                    patch('capture.game',return_value=(42,w,h,s)),patch('capture.read_region') as read:
                read.return_value=None
                task_regions([],skip=(0,2))
                banner=read.call_args.args[1][1]
                mx,my,mw,mh=map_box(frame)
                for zoom in (.8,1.,1.3):
                    ui=Island(_island_scale(frame,None,zoom))
                    size=ui.p(WIDTH),ui.p(HEAD_H)
                    left,top=place(frame,size,None)
                    assert left==x+(w-size[0])//2 and left>=mx+mw+round(mw*.45)
                    assert y<=top and top+size[1]<=y+min(banner,round(60*s))
                    if ratio==1 and zoom==1 and s>=.75:
                        assert top==y+round(10*s)
                    assert snap(frame,left,top,size[0]) is None
                    assert place(frame,(size[0],ui.p(135)),None,size[1])==(left,top)
                pos=snap(frame,mx+mw+2,my,size[0])
                assert isinstance(pos,tuple) and place(frame,size,pos)[0]>=mx+mw+round(mw*.45)
                assert snap(frame,x+1,my)=='left'
                assert snap(frame,x+w//2,y+round(90*s)) is not None
    print('PASS centered dock, game/UI scale, actual banner ROI, minimap and H clearance')


def ring_layout():
    for scale in (.75,1.,1.5,2.):
        ui=Island(scale)
        p=ui.p
        head=ui.header('您已进入 教堂北区',0,0)
        for counts,percent,note in (((0,26),'0%','剩余 26'),((18,26),'69%','剩余 8'),
                                    ((26,26),'100%','已全部完成'),((0,0),'—','本区暂无')):
            with patch.object(ui,'label',wraps=ui.label) as labels:
                body=ui.area_body(counts,counts)
            calls=labels.call_args_list
            assert [c.args[3] for c in calls]==[percent,'本区宝箱',note,percent,'本区任务',note]
            for c in calls:
                d,x,y,text,size,*rest=c.args
                anchor=rest[2] if len(rest)>2 else 'lm'
                f=font(p(size),len(rest)>1 and rest[1])
                a,b,u,v=d.textbbox((p(x),p(y)),text,font=f,anchor=anchor)
                left=0 if x<WIDTH/2 else body.width//2
                assert left<a<u<left+body.width//2 and 0<b<v<body.height,(scale,text,a,b,u,v)
                if text==percent:
                    assert u-a<=p(46) and v-b<p(42)
            im=compose(head,body,1.,False,mood='area',centered_head=True,peek_rem=.6)
            assert im.width==p(WIDTH) and p(120)<=im.height<=p(138)
            assert round(head.height*1.12)+body.height<=im.height
            assert im.getpixel((0,0))[3]==0 and im.getpixel((im.width-1,im.height-1))[3]==0
        assert ui.area_body(None,(0,0)).size==(p(WIDTH),p(84))
        before,after = [compose(head,body,t,False).height for t in (.27999,.28)]
        assert 0<=after-before<=1
        for green in (False,True):
            rings=[activity_ring(p(62),n,green) for n in (0,69,100)]
            assert rings[1] is activity_ring(p(62),69,green)
            opacity=[sum(im.getchannel('A').histogram()[200:]) for im in rings]
            assert opacity[0]<opacity[1]<opacity[2]
            assert all(im.getpixel((im.width//2,im.height//2))[3]==0 for im in rings)
        widths={ui.header(f'临河区 · 精工宝箱   沿街约{m}米 {e}',18,-32).width
                for m in (9,10,36,99,100,999,1000) for e in ('↑4m','↓14m')}
        assert len(widths)==1 and max(widths)<=p(WIDTH)
    print('PASS ring progress, empty/hidden categories, bounds, metrics and width across 4 scales')


def memory():
    proc = win32api.GetCurrentProcess()
    info = win32process.GetProcessMemoryInfo(proc)
    count = ct.windll.user32.GetGuiResources(ct.c_void_p(-1),0)
    return round(info['WorkingSetSize']/1048576,2),count


def area_window(r,g,hwnd,pump):
    p,hud=r.play,r.guide
    x,y,w,h=r.frame_rect
    p.zone=r.current_area()
    p.area_progress=((18,26),(6,15))
    for action in ('right','reward','hold'):
        p.peek,p.until,p.peek_total='area',time.monotonic()+3.8,3.8
        r.update_guide()
        pump()
        assert hud.job is None and hud.level==1 and hud.content[0]=='area'
        assert hud._head_args[1]==f'您已进入 {p.zone}' and hud._is_centered_anchor()
        assert gui.GetWindowRect(hwnd)==hud.bounds
        with patch.object(hud.surface,'present',wraps=hud.surface.present) as upload:
            r.update_guide()
            upload.assert_not_called()
        seen=[]
        with patch.dict(g,task_regions=lambda covers,*a,**kw: seen.extend(covers)):
            r.scan_regions(p.hwnd,time.monotonic(),False,None,())
            assert seen==[hud.bounds] and p.peek=='area'
            if action!='right':
                seen.clear()
                pos=hud.bounds[:2]
                if action=='hold':
                    with patch.object(hud.surface,'anchor',(18,14)):
                        r.scan_regions(p.hwnd,time.monotonic(),True,None,())
                else:
                    with patch.object(r.tracker,'last_event',(r.boxes[0][1],time.monotonic())):
                        r.scan_regions(p.hwnd,time.monotonic(),False,None,())
                assert seen==[gui.GetWindowRect(hwnd)] and hud.level==0
                assert seen[0][:2]==pos and seen[0][3]<=y+round(60*min(w/1920,h/1080))
                r.update_guide()
            else:
                gui.SendMessage(hwnd,wc.WM_RBUTTONUP,0,0)
                hud.pointer()
                assert hud.job is not None
        assert not p.peek and not p.area_note and not p.peek_total
        pump()
        a,b,c,d=hud.bounds
        assert d<=y+round(60*min(w/1920,h/1080)) and a==x+(w-(c-a))//2
        assert not hud.body and not hud.job
    print('PASS native area window, idle, full covers, right-click, held pointer and pre-scan clearance')


def benchmark():
    before = gui.GetForegroundWindow()
    assert before
    r,g,tmp = create()
    hud = r.guide
    game = None
    frames,draws,durations = [],[],[]
    left = win32api.GetSystemMetrics(76)+win32api.GetSystemMetrics(78)+200
    def pump(limit=.7):
        end = time.perf_counter()+limit
        while hud.job and time.perf_counter()<end:
            # 只执行悬浮窗的动画定时器，避免显示或激活桌面设置面板。
            r.root.tk.dooneevent(_tkinter.TIMER_EVENTS | _tkinter.DONT_WAIT)
            time.sleep(.001)
    def toggle(mode):
        r.play.peek = mode
        frames.clear()
        start = time.perf_counter()
        r.update_guide()
        pump()
        elapsed = (time.perf_counter()-start)*1000
        assert hud.job is None and hud.level==float(bool(mode))
        assert hud.bounds and gui.GetWindowRect(hwnd)==hud.bounds
        assert hud.bounds[0]>=left and gui.GetForegroundWindow()==before
        if not mode:
            assert hud.body is None
        return round(elapsed,1),len(frames)
    try:
        assert hud.surface is None and not r.live and gui.GetForegroundWindow()==before
        r.root.update_idletasks()
        assert r.play.panel()
        # Tk 第一次创建隐藏主窗时可能激活它。实际使用中，启动完成后才切回游戏。
        if gui.GetForegroundWindow()==r.play.panel():
            game = gui.CreateWindowEx(wc.WS_EX_TOOLWINDOW,'Static','Radar HUD test',
                                      wc.WS_POPUP,left,20,120,80,0,0,0,None)
            gui.ShowWindow(game,wc.SW_SHOW)
            r.play.activate(game)
            before = game
        assert before!=r.play.panel() and gui.GetForegroundWindow()==before
        r.ui.chests()
        r.manual(Fix(1270,1711,288,.66))
        r.frame_rect=(left,0,3200,2000)
        r.live=True
        r.status='已定位'
        r.render()
        r.play.focus(before)
        r.render()
        assert gui.GetForegroundWindow()==before and hud.surface is not None
        hwnd = hud.surface.hwnd
        assert gui.GetWindowLong(r.play.panel(),-20)&PASS_THROUGH==PASS_THROUGH
        assert gui.GetWindowLong(hwnd,-20)&PASS_THROUGH==NO_ACTIVATE
        assert not hud.job and gui.GetForegroundWindow()==before
        assert gui.IsWindowVisible(hwnd) and hud.bounds[0]>=left
        assert memory()[1]>=2
        print('PASS hidden panel passthrough, interactive HUD, foreground unchanged, no idle animation',memory(),flush=True)
        draw = hud.surface.present
        def present(im,origin):
            start = time.perf_counter()
            draw(im,origin)
            frames.append(time.perf_counter())
            draws.append((frames[-1]-start)*1000)
            assert gui.GetForegroundWindow()==before
            assert origin[0]==left+(r.frame_rect[2]-im.width)//2
            assert gui.GetWindowRect(hwnd)==hud.bounds
        hud.surface.present = present
        r.update_guide()
        assert not frames
        r.play.peek='map'
        r.update_guide()
        pump(.055)
        assert 0<hud.level<1
        toggle(None)
        r.play.peek='detail'
        r.update_guide()
        with patch('guide.gui.GetForegroundWindow',return_value=0):
            pump()
        assert not hud.bounds and not hud.job and not gui.IsWindowVisible(hwnd)
        r.play.focus(None)
        r.play.focus(before)
        r.update_guide()
        print('PASS reversal and cancel on lost focus')
        for i in range(14):
            durations.extend([toggle('map' if i%2==0 else 'detail'),toggle(None)])
            if i in (1,7,13):
                print('cycles',i+1,memory(),flush=True)
                if i==1:
                    warm=memory()
        print('ms and frames',durations)
        print('median ms',median(t for t,count in durations),'median frames',median(n for t,n in durations),
              'native ms p95',round(sorted(draws)[int(len(draws)*.95)],2))
        assert min(n for t,n in durations)>=3
        assert memory()[1]==warm[1] and memory()[0]-warm[0]<10
        assert tile.cache_info().currsize<=12
        assert hud.surface.hwnd==hwnd
        area_window(r,g,hwnd,pump)
        r.play.focus(None)
        assert not gui.IsWindowVisible(hwnd)
        hud.close()
        assert not gui.IsWindow(hwnd) and gui.GetForegroundWindow()==before
        assert memory()[1]<=warm[1]-2
        print('PASS repeated animation, stable GDI objects, native window released')
        g['capture'].assert_not_called()
    finally:
        if game:
            gui.DestroyWindow(game)
        r.root.destroy()
        tmp.cleanup()


def background():
    r,g,tmp = create()
    try:
        with patch.dict(g,game=lambda: next(inputs)),patch('time.sleep') as pause:
            inputs = iter([True,True,None])
            g['wait_for_desktop']()
            assert pause.call_count==2
        assert not r.live and not r.reader and not r.guide.surface
        r.live = True
        with patch.dict(g,capture=lambda:None,task_regions=lambda *_:None):
            r.pad.ocr = 'Windows'
            r.read_tasks(42)
            first = r.reader
            deadline = time.monotonic()+10
            while first.busy:
                assert not first.failed and time.monotonic()<deadline
                time.sleep(.01)
            proc = first.proc
            r.tick()
            assert r.reader==first and not first.closed
            r.root.after_cancel(r.tick_job)
            r.reader_until = time.monotonic()-.2
            r.tick()
            assert not r.reader and first.closed
            proc.wait(timeout=4)
            r.read_tasks(43)
            assert r.reader and r.reader!=first
            r.manual(None)
            assert not r.reader and not r.tick_job
        g['capture'].assert_not_called()
        print('PASS startup guard, OCR retained on quick switch, stopped after timeout and restarted')
    finally:
        r.root.destroy()
        tmp.cleanup()


if __name__=='__main__':
    benchmark()
    background()
    docking()
    ring_layout()
