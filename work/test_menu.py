"""隔离回放。只在测试窗口之间交接焦点，不发送任何系统按键。"""
import _tkinter
import json
import time
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import patch
import win32api
import win32gui as gui
import win32con as wc
from preview_ui import create
from test_bar import click,settle,labels
from gamepad import Controls,BUTTONS
from locator import Fix


def preferences(r):
    pad = r.pad
    old = dict(map=768,detail=0,skip=0,view=0,mark=0,undo=0)
    pad.path.write_text(json.dumps(dict(keys=old,enabled=True,mode='精简')),'utf8')
    pad.load()
    assert pad.keys==dict(old,menu=0,recover=0) and not any(v for t in pad.bindings.values() for v in t.values())
    r.ui.expanded = True
    r.render()
    click(r,80,258)
    click(r,420,468)
    pad.listen(0)
    pad.listen(48)
    pad.listen(0)
    assert pad.keys['menu']==48
    click(r,132,99)
    click(r,208,478)
    keys = r.play.keys
    event = SimpleNamespace(keycode=119,state=0)
    with patch('hotkeys.down',side_effect=lambda k:k==17):
        keys.press(event)
        keys.held.clear()
        assert pad.bindings['键盘']['menu']==631
        click(r,218,177)
        keys.press(event)
        keys.held.clear()
        assert pad.listening and pad.bindings['键盘']['map']==0 and '已用于' in pad.message
        r.escape(None)
    click(r,413,478)
    with patch('hotkeys.down',return_value=False):
        keys.poll(False,True)
    with patch('hotkeys.down',side_effect=lambda k:k==5):
        keys.poll(False,True)
    saved = Controls(pad.path)
    assert saved.keys==dict(old,menu=48,recover=0)
    assert saved.bindings==pad.bindings and saved.bindings['鼠标']['menu']==5
    assert saved.desktop and saved.enabled
    click(r,49,26)
    assert r.ui.floating and r.ui.expanded
    print('PASS legacy bindings, keyboard, side button, controller, conflict, cancel, reload')


def inputs(r):
    play,k = r.play,r.play.keys
    mask = set()
    r.pad.bindings['键盘']['map'] = 120
    r.pad.bindings['鼠标']['mark'] = 4
    r.pad.bindings['键盘']['menu'] = 0
    r.fix = Fix(1248,1691,288,.66)
    r.status = '已定位'
    r.live = True
    r.render()
    play.focus(42)
    with patch('hotkeys.down',side_effect=mask.__contains__),patch.object(play,'execute') as execute, \
            patch.object(play,'toggle') as toggle,patch.object(gui,'GetForegroundWindow',return_value=42):
        def sample(*codes):
            mask.clear()
            mask.update(codes)
            k.poll(True,False)
        sample()
        sample(5)
        sample(5)
        assert toggle.call_count==1
        sample()
        sample(120)
        sample(120)
        assert execute.call_count==1 and execute.call_args.args[0]=='map'
        sample()
        with patch('hotkeys.time.monotonic',return_value=5):
            sample(4)
        r.status = '已暂停'
        with patch('hotkeys.time.monotonic',return_value=6.1):
            sample(4)
        assert execute.call_count==1
        r.status = '已定位'
        sample()
        with patch('hotkeys.time.monotonic',return_value=7):
            sample(4)
        with patch('hotkeys.time.monotonic',return_value=8.1):
            sample(4)
            sample(4)
        assert execute.call_count==2 and execute.call_args.args[0]=='mark'
        k.poll(False,False)
        sample(5)
        assert toggle.call_count==1
    r.pad.bindings['键盘']['menu'] = 631
    play.focus(None)
    r.manual(None)
    print('PASS held keys trigger once, focus guards, mark requires a stable target for 1s')


def start_test(r,parent):
    gui.ShowWindow(parent,wc.SW_SHOW)
    r.play.activate(parent)
    deadline = time.monotonic()+.45
    while gui.GetForegroundWindow()!=parent and time.monotonic()<deadline:
        r.root.update()
        time.sleep(.003)
    if gui.GetForegroundWindow()==parent:
        return
    # 后台启动不一定能激活窗口。仅在 Windows 拒绝时等待正常点击。
    ready = tk.BooleanVar(r.root,False)
    start = tk.Button(r.root,text='点击开始焦点测试（仅限两个测试窗口）',
                      font=('Microsoft YaHei UI',12),command=lambda:ready.set(True))
    r.root.title('寻宝雷达 · 焦点测试')
    r.root.geometry('+80+100')
    start.place(relwidth=1,relheight=1)
    print('WAIT waiting for explicit test activation',flush=True)
    timer = r.root.after(90000,lambda:ready.set(False))
    r.root.wait_variable(ready)
    r.root.after_cancel(timer)
    start.destroy()
    assert ready.get() and gui.GetForegroundWindow()==r.play.panel(), 'test panel was not activated'
    r.position(0,0)
    r.root.update_idletasks()
    r.play.activate(parent)
    deadline = time.monotonic()+.45
    while gui.GetForegroundWindow()!=parent and time.monotonic()<deadline:
        r.root.update()
        time.sleep(.003)


def windows(r,g):
    p = r.play
    k = p.keys
    left = win32api.GetSystemMetrics(76)+win32api.GetSystemMetrics(78)+200
    parent = gui.CreateWindowEx(wc.WS_EX_TOOLWINDOW,'Static','Radar focus test',
                                wc.WS_POPUP,left,20,120,80,0,0,0,None)
    r.position = lambda w,h:r.root.geometry(f'+{left}+20')
    callbacks = []
    r.root.report_callback_exception = lambda *args:callbacks.append(args)
    try:
        r.ui.return_bar()
        r.ui.expanded = False
        r.render()
        g['show_desktop'](r.root)
        r.root.update()
        start_test(r,parent)
        assert gui.GetForegroundWindow()==parent, 'test window cannot take focus'
        r.live = True
        r.status = '已定位'
        p.focus(parent)
        p.window('精简')
        k.register(631)
        assert k.registered==631
        actual = gui.GetClassName
        def name(hwnd):
            return 'UnrealWindow' if hwnd==parent else actual(hwnd)
        def wait_menu():
            limit = time.monotonic()+.45
            while (p.switching or gui.GetForegroundWindow()!=p.panel()) and time.monotonic()<limit:
                r.root.update()
                time.sleep(.001)
            assert p.target==parent and gui.GetForegroundWindow()==p.panel(),(p.target,parent,gui.GetForegroundWindow(),p.panel(),r.notice)
            r.root.update()
            assert not callbacks,callbacks

        def wait_return():
            limit = time.monotonic()+.45
            # 单步处理切换，避免 update 在慢帧中顺带执行下一次游戏读屏。
            while p.target and time.monotonic()<limit:
                r.root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT)
                time.sleep(.001)
            assert gui.GetForegroundWindow()==parent and p.hwnd==parent and not p.target and not p.peek
            r.root.after_cancel(r.tick_job)
            r.tick_job = None

        def trigger():
            gui.PostMessage(k.window,0x312,1,(119<<16)|2)
            deadline = time.monotonic()+.5
            while not k.triggered and time.monotonic()<deadline:
                r.root.tk.dooneevent(_tkinter.WINDOW_EVENTS | _tkinter.DONT_WAIT)
            assert k.triggered
            k.poll(bool(p.hwnd),bool(p.target))
            assert not callbacks,callbacks
        with patch.object(gui,'GetClassName',side_effect=name),patch.object(gui,'GetWindowText',return_value='SilverPalace'):
            trigger()
            wait_menu()
            if r.slide_job is not None:
                click(r,220,30)
                assert p.target==parent and not p.switching
            settle(r)
            assert r.ui.expanded and r.ui.selection==(16,76,352,88)
            assert r.ui.hit(38,135)[4]==r.ui.hit(325,108)[4]==r.ui.filters
            assert r.ui.hit(185,31)[4]==p.resume and labels(r).count('返回游戏')==1
            assert '菜单 / 回游戏' not in labels(r) and '改键  ›' not in labels(r)
            assert r.root.focus_get()==r.cv
            r.cv.event_generate('<KeyPress-Return>')
            r.cv.event_generate('<KeyRelease-Return>')
            assert r.ui.page=='筛选',r.ui.page
            p.menu_input(0)
            p.menu_input(BUTTONS['↓'])
            p.menu_input(0)
            assert r.ui.selection!=(16,12,82,35)
            p.menu_input(BUTTONS['B'])
            p.menu_input(0)
            assert r.ui.floating
            # 首页只保留一个改键入口，从目标卡向下两次即可到达。
            for action in (r.ui.display,r.ui.controller):
                p.menu_input(BUTTONS['↓'])
                p.menu_input(0)
                assert r.ui.hit(*r.ui.selection[:2])[4]==action
            p.menu_input(BUTTONS['A'])
            p.menu_input(0)
            assert r.ui.page=='手柄',r.ui.page
            trigger()
            wait_return()
            p.check(0,10.)
            # 模拟按住组合键打开时，不能让已连接的实体手柄插入一次松开。
            with patch.object(p,'read_pad',return_value=48):
                p.check(48,10.1)
                wait_menu()
                p.menu_input(48)
            p.menu_input(0)
            assert p.target==parent
            p.menu_input(16)
            p.menu_input(48)
            p.menu_input(32)
            p.menu_input(0)
            wait_return()
            assert not callbacks,callbacks
            assert not r.done
            held = set()
            with patch('hotkeys.down',side_effect=held.__contains__):
                k.poll(True,False)
                held.add(5)
                k.poll(True,False)
                wait_menu()
                k.poll(False,True)
                assert p.target==parent
                held.clear()
                k.poll(False,True)
                held.add(5)
                k.poll(False,True)
                wait_return()
            r.status = '已定位'
            with patch.object(p,'activate') as denied:
                p.toggle()
                limit = time.monotonic()+.5
                while p.switching and time.monotonic()<limit:
                    r.root.update()
                    time.sleep(.002)
                denied.assert_called_once_with(p.panel())
                assert not p.switching and not p.target and p.hwnd==parent
                assert 'Alt+Tab' in r.notice and not r.ui.expanded and gui.GetForegroundWindow()==parent
                assert not r.done and r.status=='已定位'
                assert p.pending_game==parent and r.ui.hit(120,20)
                assert '点击进入菜单' in ''.join(r.cv.itemcget(i,'text') for i in r.cv.find_all() if r.cv.type(i)=='text')
                p.pending_until=time.monotonic()-.1
                p.accept_pending()
                assert not p.pending_game and not r.ui.hits and gui.GetForegroundWindow()==parent
                denied.assert_called_once_with(p.panel())
            print('PASS denied activation keeps game in front, no false menu, no second focus request')
            p.stop()
            assert not k.registered
            g['capture'].assert_not_called()
            print('PASS Windows hotkey, real focus round trips, nested pages, keyboard + pad navigation, side-button round trip')
    finally:
        gui.DestroyWindow(parent)


if __name__=='__main__':
    r,g,tmp = create()
    try:
        preferences(r)
        inputs(r)
        windows(r,g)
    finally:
        r.root.destroy()
        tmp.cleanup()
