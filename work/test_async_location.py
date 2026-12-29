"""仅用内存数据与已有小地图回放，不读桌面。"""
import threading
import ctypes as ct
import time
import win32gui
import numpy as np
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PIL import Image, ImageChops
from preview_ui import create
import capture
from locator import Fix, Locator, nearby, overexposed, spectrum


def prediction():
    loc = Locator(Image.new('L',(512,512)))
    with patch('locator.time.monotonic') as clock:
        def step(t,x,y):
            clock.return_value = t
            loc._record_fix(Fix(x,y,0,.82))
        step(10,100,100)
        step(10.125,108,100)
        assert loc.predicted_center(10.25) is None
        step(10.25,116,100)
        assert loc.predicted_center(10.31) is None
        assert loc.predicted_center(10.3125)==(120,100)
        assert loc.predicted_center(10.6)==(130,100)
        step(10.375,116,108)
        assert loc.predicted_center(10.5) is None
        step(10.5,116,116)
        assert loc.predicted_center(10.625)==(116,124)
        with patch('locator.compass',return_value=0),patch.object(loc,'refine',side_effect=[None,loc.last]) as refine:
            clock.return_value = 10.625
            assert loc.search(Image.new('L',(192,192)))==loc.last
            assert [c.args[1:3] for c in refine.call_args_list]==[(116,124),(116,116)]
        step(10.625,116,116)
        assert loc.predicted_center(10.75) is None
        step(10.75,116,124)
        step(10.875,116,125)
        assert loc.predicted_center(11) is None
    print('PASS two steady steps, 4px threshold, cap, fallback, turn and stop')


def exposure_boundary():
    for bright in (0,1,127,128,129,255,256):
        for low,high in ((194,215),(194,216),(204,205),(204,207)):
            pixels = np.full(256,low,dtype=np.uint8)
            pixels[:bright] = high
            assert overexposed(pixels)==(np.median(pixels.astype(np.float32))>=205)
    print('PASS HDR median threshold including a half-bright image')


def background_map(r,g,image,fix):
    hud = r.guide
    started,release = threading.Event(),threading.Event()
    original = Image.open
    def slow(path,*args,**kw):
        if path==g['BASE']/'city.png':
            assert threading.current_thread() is not threading.main_thread()
            started.set()
            assert release.wait(3)
        return original(path,*args,**kw)
    r.fix,r.frame_rect = fix,(0,0,1920,1080)
    r.boxes = nearby(fix,r.points,set(),False)[:3]
    r.walk = [(0,0),(145,0)]
    gui = SimpleNamespace(GetForegroundWindow=lambda:42)
    with patch('guide.gui',gui),patch.object(r.play,'hwnd',42),patch.object(hud,'present'), \
            patch.object(hud,'animate'),patch.object(Image,'open',slow), \
            patch.object(r,'update_guide',side_effect=lambda:hud.show('地图',12,0)):
        r.update_guide()
        assert started.wait(1) and not hud._map_job
        r.play.peek = 'map'
        r.update_guide()
        assert hud._map_job and hud.body is None
        r.worker.submit(g['LocationFrame'](image,(r.scan_session,42,False),time.monotonic(),True))
        wait_result(r.worker)
        assert r.worker.take().fix==fix
        hud.hide()
        assert hud._map_job is None
        r.update_guide()
        release.set()
        end = time.monotonic()+3
        while hud.body is None:
            assert time.monotonic()<end
            r.root.update()
            time.sleep(.002)
        assert hud.content[0]=='map' and hud._map_job is None
        hud.hide()
    r.play.peek = None
    print('PASS location during far map load, cancel and resume')


def live_map(r,g):
    assert r.observer.city is r.gray_city and r.gray_city.mode=='L'
    with Image.open('work/live.png') as src:
        image = src.convert('RGB')
    loc = r.locator
    fix = loc.locate(image)
    assert fix and (fix.x,fix.y)==(2081,490)
    with patch('locator.spectrum',wraps=spectrum) as transform:
        loc.reset()
        gray = image.convert('L')
        hit = loc.refine(gray,fix.x,fix.y,fix.angle)
        assert hit and (hit.x,hit.y)==(fix.x,fix.y)
        assert loc.refine(Image.new('L',gray.size),fix.x,fix.y,fix.angle) is None
        assert transform.call_count==1
        loc.refine(gray,fix.x+1,fix.y,fix.angle)
        assert transform.call_count==2
    loc.last = Fix(100,100,0,.9)
    with patch.object(r,'tick'),patch.object(r.play,'poll_start'),patch.object(r.play,'allow_return'), \
            patch.dict(g,Locator=Mock(side_effect=AssertionError('second locator'))):
        r.start_live()
        assert 'locator' not in vars(r)
        r.worker.submit(g['LocationFrame'](image,(r.scan_session,42,False),time.monotonic(),True))
        wait_result(r.worker)
        result = r.worker.take()
        assert not result.error and result.fix==fix and loc.last==fix
    assert r.streets.crop((4050,900,4250,1040)).mode=='RGB' and 'city' not in vars(r)
    background_map(r,g,image,fix)
    r.manual(None)
    del r.city
    r.play.mode = '完整面板'
    with patch.object(r,'tick'),patch.object(r.play,'poll_start'),patch.object(r.play,'allow_return'):
        r.start_live()
    assert 'city' in vars(r) and r.streets.city is r.city
    wide = r.streets.crop((2100,1100,3600,1300))
    assert not ImageChops.difference(wide,r.city.crop((1050,550,1800,650))).getbbox()
    assert not ImageChops.difference(r.gray_city,r.city.convert('L')).getbbox()
    print('PASS shared gray map, tile refresh, frame changes, screenshot handoff and color fallback')


def single_window(g):
    root = g['tk'].Tk()
    root.withdraw()
    try:
        with patch.object(g['Radar'],'render') as render:
            radar = g['Radar'](root,auto_exit=True)
            render.assert_not_called()
            assert not radar.cv.find_all() and not root.winfo_viewable()
            live_map(radar,g)
    finally:
        root.destroy()
    print('PASS single-window startup skips the hidden classic canvas')


def resources():
    for failure in ('src','dst','bitmap','select','blit','focus','ok'):
        gui,ui = Mock(),Mock()
        gui.ClientToScreen.return_value = (0,0)
        gui.GetForegroundWindow.side_effect = [42,42,0 if failure=='focus' else 42]
        gui.GetDC.return_value = 88
        src = ui.CreateDCFromHandle.return_value
        dst = src.CreateCompatibleDC.return_value
        bitmap = ui.CreateBitmap.return_value
        bitmap.GetHandle.return_value = 99
        bitmap.GetBitmapBits.return_value = bytes(16)
        ops = dict(src=ui.CreateDCFromHandle,dst=src.CreateCompatibleDC,bitmap=bitmap.CreateCompatibleBitmap,
                   select=dst.SelectObject,blit=dst.BitBlt)
        if failure in ops:
            ops[failure].side_effect = RuntimeError(failure)
        if failure=='bitmap':
            bitmap.GetHandle.side_effect = AssertionError('invalid handle')
        with patch.multiple(capture,gui=gui,win32ui=ui):
            try:
                out = capture.read_region(42,(0,0),(2,2),(2,2))
                assert failure in ('ok','focus') and (out is None)==(failure=='focus')
            except RuntimeError as exc:
                assert str(exc)==failure
        gui.ReleaseDC.assert_called_once_with(0,88)
        assert dst.DeleteDC.call_count==int(failure not in ('src','dst'))
        assert gui.DeleteObject.call_count==int(failure not in ('src','dst','bitmap'))
        if failure in ('blit','focus','ok'):
            dst.SelectObject.assert_called_with(dst.SelectObject.return_value)
    print('PASS GDI partial allocation, failed selection/blit, foreground loss, restoration and release')


def memory_gdi():
    # 画一块纯白内存位图作源，绝不从桌面复制像素。
    mem = win32gui.CreateCompatibleDC(0)
    bmp = win32gui.CreateBitmap(32,32,1,32,None)
    old = win32gui.SelectObject(mem,bmp)
    count = ct.windll.user32.GetGuiResources
    count.argtypes = (ct.c_void_p,ct.c_uint)
    gui = SimpleNamespace(GetForegroundWindow=lambda:42,ClientToScreen=lambda *_:(0,0),GetDC=lambda _:mem,
                          ReleaseDC=lambda *_:None,DeleteObject=win32gui.DeleteObject)
    try:
        win32gui.PatBlt(mem,0,0,32,32,0x00FF0062)
        with patch.object(capture,'gui',gui):
            for n in range(1001):
                frame = capture.read_region(42,(0,0),(32,32),(32,32))
                assert frame.getpixel((1,1))==(255,255,255)
                if n==0:
                    start = count(-1,0)
            assert start>=2 and count(-1,0)==start
            print('PASS 1000 memory GDI reads, handles',start,'->',count(-1,0))
    finally:
        win32gui.SelectObject(mem,old)
        win32gui.DeleteObject(bmp)
        win32gui.DeleteDC(mem)


def wait_result(worker):
    end = time.monotonic()+3
    while worker.result is None:
        assert time.monotonic()<end
        time.sleep(.001)


def queue(r,g):
    started,release = threading.Event(),threading.Event()
    seen = []
    def track(im):
        assert threading.current_thread() is not threading.main_thread()
        x = im.getpixel((0,0))
        seen.append(x)
        if x in (1,4,7):
            started.set()
            assert release.wait(3)
        return Fix(x,100,0,.8)
    loc = Mock(track=track,candidate=None)
    gui = SimpleNamespace(GetForegroundWindow=lambda:42)
    def send(x):
        r.poll_location(42,Image.new('L',(192,192),x))
    with patch.dict(g,Locator=lambda city:loc,gui=gui),patch.object(r,'track_chests') as obs,patch.object(r,'read_tasks') as read:
        r.live = True
        worker = r.worker = g['LocationWorker'](r.gray_city)
        send(1)
        assert started.wait(2)
        send(2)
        send(3)
        assert not r.fix and not read.called
        release.set()
        wait_result(worker)
        end = time.monotonic()+2
        while not worker.result.fix or worker.result.fix.x!=3:
            assert time.monotonic()<end
            time.sleep(.001)
        assert r.poll_location(42,None) and seen==[1,3] and r.fix.x==3
        assert obs.call_args.args[0].getpixel((0,0))==3
        read.assert_called_once_with(42)
        send(3)
        wait_result(worker)
        assert r.poll_location(42,None) and seen==[1,3] and obs.call_args.kwargs['stationary']
        started.clear()
        release.clear()
        send(4)
        assert started.wait(2)
        send(5)
        r.reset_scan()
        send(6)
        release.set()
        wait_result(worker)
        assert r.poll_location(42,None) and seen==[1,3,4,6] and r.fix.x==6
        started.clear()
        release.clear()
        send(7)
        assert started.wait(2)
        r.manual(None)
        release.set()
        worker.thread.join(2)
        assert not worker.thread.is_alive() and not worker.take() and not r.fix
    print('PASS single worker, newest frame, original image, freeze, stale session, manual stop')


def real_tick(r,g):
    with Image.open('work/live.png') as src:
        image = src.convert('RGB')
    gui = SimpleNamespace(GetForegroundWindow=lambda:42,GetClassName=lambda _:'UnrealWindow',
                          GetWindowText=lambda _:'SilverPalace',GetClientRect=lambda _:(0,0,1920,1080),
                          ClientToScreen=lambda *_:(0,0))
    threads,beats = [],[]
    entered,release = threading.Event(),threading.Event()
    track = Locator.track
    def slow(loc,frame):
        entered.set()
        assert release.wait(2)
        return track(loc,frame)
    def heartbeat():
        if entered.is_set():
            beats.append(time.monotonic())
        if len(beats)<6:
            r.root.after(8,heartbeat)
        else:
            release.set()
    with patch.dict(g,gui=gui,capture=lambda:image),patch.object(r.play,'poll_start'), \
            patch.object(r.play,'allow_return'),patch.object(r,'render'),patch.object(r,'track_chests'), \
            patch.object(r,'read_tasks',side_effect=lambda _:threads.append(threading.current_thread())), \
            patch.object(Locator,'track',slow):
        r.root.after(8,heartbeat)
        r.start_live()
        worker = r.worker
        end = time.monotonic()+5
        while not threads:
            assert time.monotonic()<end,getattr(r,'problem',r.status)
            r.root.update()
            time.sleep(.002)
        assert len(beats)==6 and r.fix and (r.fix.x,r.fix.y)==(2081,490)
        assert all(t is threading.main_thread() for t in threads)
        r.root.after_cancel(r.tick_job)
        r.tick_job = None
        r.poll_location(42,image)
        wait_result(worker)
        r.under = True
        assert not r.poll_location(42,None)
        r.under = False
        r.poll_location(42,image)
        wait_result(worker)
        gui.GetForegroundWindow = lambda:99
        assert not r.poll_location(42,None)
        gui.GetForegroundWindow = lambda:42
        r.poll_location(42,image)
        wait_result(worker)
        worker.result.at -= 1
        assert not r.poll_location(42,None) and not r.fix
        r.root.destroy()
        worker.thread.join(2)
        assert not worker.thread.is_alive() and r.worker is None
    print('PASS Tk live tick with real FFT, main-thread OCR, floor, foreground, expiry and destroy')


if __name__=='__main__':
    prediction()
    exposure_boundary()
    resources()
    memory_gdi()
    r,g,tmp = create()
    try:
        single_window(g)
        queue(r,g)
        real_tick(r,g)
    finally:
        if r.worker:
            r.stop_location()
        tmp.cleanup()
