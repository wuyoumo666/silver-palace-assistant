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
from guide import PASS_THROUGH, NO_ACTIVATE
from streets import tile


def memory():
    proc = win32api.GetCurrentProcess()
    info = win32process.GetProcessMemoryInfo(proc)
    count = ct.windll.user32.GetGuiResources(ct.c_void_p(-1),0)
    return round(info['WorkingSetSize']/1048576,2),count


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
