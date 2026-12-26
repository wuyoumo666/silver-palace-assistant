"""只给本程序的回调喂内存中的测试包，不向系统或游戏发送输入。"""
import ctypes as ct
import struct
import time
from unittest.mock import Mock, patch, call
from preview_ui import create
import hotkeys as h
import play
from locator import Fix
from quests import QIDS


def raw(k,vk,up=False,age=0):
    def read(handle,command,data,size,header):
        assert handle==0x100000001 and command==0x10000003 and header==h.HEADER
        if vk in h.MOUSE:
            struct.pack_into('H',data,header+4,h.MOUSE_DOWN[vk] << int(up))
            return header+24
        struct.pack_into('I',data,0,1)
        struct.pack_into('HHHHII',data,header,0,int(up),0,vk,0,0)
        return header+16
    with patch.object(h.user32,'GetRawInputData',side_effect=read), \
            patch.object(h.user32,'GetMessageTime',return_value=1000-age), \
            patch.object(h.win32api,'GetTickCount',return_value=1000),patch.object(h.gui,'DefWindowProc'):
        k.mouse_input(k.window,0xff,1,0x100000001)


def presses(r):
    k = r.play.keys
    r.play.hwnd = 42
    kb,ms = r.pad.bindings['键盘'],r.pad.bindings['鼠标']
    kb.update(menu=0,view=72)
    ms.update(map=6,detail=5,skip=4)
    held = set()
    with patch.object(h.gui,'GetForegroundWindow',return_value=42) as fg, \
            patch.object(h,'down',side_effect=held.__contains__),patch.object(r.play,'execute') as execute, \
            patch.object(h.time,'monotonic',return_value=10.) as clock:
        def poll():
            k.poll(True,False)
        def actions():
            return [c.args[0] for c in execute.call_args_list]
        poll()
        assert k.raw and k.usages()==(2,6) and ct.sizeof(h.RawDevice)==8+ct.sizeof(ct.c_void_p)
        for vk in (6,5,4,118,121,122,72):
            raw(k,vk)
            raw(k,vk,True)
        assert len(k.action_pulses)==7
        for _ in range(8):
            poll()
        assert actions()==['map','detail','skip','map','detail','skip','view']
        execute.reset_mock()
        clock.return_value += .3
        held.add(16)
        raw(k,118)
        poll()
        clock.return_value += .4
        raw(k,118)
        poll()
        raw(k,118,True)
        kb['view'] = 0x400|118
        poll()
        raw(k,118)
        raw(k,118,True)
        poll()
        assert actions()==['map','view']
        kb['view'] = 72
        poll()
        held.add(121)
        poll()
        clock.return_value += .3
        raw(k,121,age=300)
        raw(k,121,True)
        poll()
        assert actions()==['map','view','detail']
        held.clear()
        poll()
        raw(k,120)
        raw(k,119)
        raw(k,72,age=510)
        raw(k,4)
        clock.return_value += .51
        poll()
        raw(k,5)
        fg.return_value = 73
        k.poll(False,False)
        assert not k.raw and not k.action_pulses and len(actions())==3
    print('PASS 64-bit packets, ordered mouse and keyboard taps, Shift, repeat, polling race, expiry, focus loss')


def feedback(r):
    p = r.play
    r.live = True
    r.web_panel = Mock(auto_exit=True)
    r.web_panel.find_window.return_value = 99
    p.hwnd = 42
    with patch.object(play.gui,'GetForegroundWindow',return_value=42) as fg, \
            patch.object(p,'activate'),patch.object(r.guide,'show') as show,patch.object(r.guide,'hide') as hide:
        for r.fix in (None,Fix(1250,1690,0,.72)):
            for action in ('map','detail'):
                r.boxes = []
                p.execute(action,None,None,time.monotonic())
                assert not p.peek and show.call_args.args[0]=='等待定位后再展开'
        r.tracker.current = QIDS['ER0801']
        r.plan.selected.add('差事')
        p.execute('detail',None,None,time.monotonic())
        assert p.peek=='quest'
        r.tracker.current = None
        p.toggle()
        limit = time.monotonic()+2
        while p.switching:
            assert time.monotonic()<limit
            r.root.update()
            time.sleep(.002)
        assert not p.peek and not p.pending_game and p.hwnd==42 and not p.target
        assert show.call_args.args[0]=='请按 Alt+Tab 切出菜单'
        hide.assert_not_called()
        fg.return_value = 99
        p.focus(None)
        assert p.target==42
    r.web_panel = None
    print('PASS no fix, no targets, quest exception, denied web focus, Alt+Tab return target')


def activation(r):
    p = r.play
    def owner(hwnd,pid):
        pid._obj.value = {42:111,99:222}[hwnd]
        return hwnd+100
    with patch.object(p,'panel',return_value=99),patch.object(play.gui,'GetForegroundWindow',return_value=42), \
            patch.object(play.gui,'IsWindow',return_value=True),patch.object(play.gui,'IsIconic',return_value=True), \
            patch.object(play.user32,'GetWindowThreadProcessId',side_effect=owner), \
            patch.object(play.user32,'AllowSetForegroundWindow',return_value=False) as allow, \
            patch.object(play.user32,'AttachThreadInput',return_value=True) as attach, \
            patch.object(play.gui,'ShowWindow',side_effect=OSError) as show, \
            patch.object(play.gui,'BringWindowToTop',side_effect=OSError), \
            patch.object(play.gui,'SetForegroundWindow',side_effect=OSError) as activate:
        p.activate(99)
        allow.assert_called_once_with(222)
        show.assert_called_once_with(99,play.wc.SW_RESTORE)
        activate.assert_called_once_with(99)
        tid = ct.windll.kernel32.GetCurrentThreadId()
        assert attach.call_args_list==[call(142,tid,True),call(199,tid,True),call(199,tid,False),call(142,tid,False)]
    print('PASS correct destination PID, restore, independent fallback and detach on errors')


if __name__=='__main__':
    r,g,tmp = create()
    try:
        presses(r)
        activation(r)
        feedback(r)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
