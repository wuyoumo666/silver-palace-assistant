"""在隐藏窗口回放菜单侧键。不向系统或游戏发送模拟按键。"""
import ctypes as ct
import struct
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import win32gui as gui

sys.path.insert(0,'outputs')
import hotkeys as h
from gamepad import Controls


def packet(flags:int):
    def read(handle,command,data,size,header):
        assert command==0x10000003 and header==struct.calcsize('@IIPP')
        struct.pack_into('H',data,header+4,flags)
        return header+24
    return read


def raw_click(k,flags:int,age:int=0):
    with patch.object(ct.windll.user32,'GetRawInputData',side_effect=packet(flags)), \
            patch.object(ct.windll.user32,'GetMessageTime',return_value=1000-age), \
            patch.object(h.win32api,'GetTickCount',return_value=1000):
        gui.SendMessage(k.window,0xff,1,0)


def replay(path:Path):
    r = Mock()
    r.pad = Controls(path)
    r.pad.bind_key('鼠标','menu',5)
    r.pad = Controls(path)
    r.play.hwnd = 42
    r.play.panel.return_value = 43
    r.play.targets.return_value = (1,None)
    k = h.Hotkeys(r)
    held = set()
    try:
        with patch.object(gui,'GetForegroundWindow',return_value=42) as fg, \
                patch.object(h,'down',side_effect=held.__contains__), \
                patch.object(h.time,'monotonic',return_value=10.) as now:
            def sample(*keys):
                held.clear()
                held.update(keys)
                k.poll(fg.return_value==42,fg.return_value==43)

            sample()
            assert k.raw and gui.IsWindow(k.window)
            raw_click(k,0x40)
            raw_click(k,0x80)
            sample()
            assert r.play.toggle.call_count==1
            fg.return_value = 43
            sample(5)
            sample()
            now.return_value += .08
            raw_click(k,0x40)
            sample(5)
            sample(5)
            assert r.play.toggle.call_count==2
            fg.return_value = 42
            sample()
            now.return_value += .3
            sample(16,5)
            raw_click(k,0x40)
            sample(16,5)
            sample()
            assert r.play.toggle.call_count==3
            print('PASS between-poll tap, quick return, Shift sprint, held and duplicate events')

            r.pad.bind_key('鼠标','map',0x405)
            sample()  # 改键后先松开，按正常游玩顺序重按组合。
            sample(16,5)
            assert r.play.execute.call_args.args[0]=='map'
            sample()
            sample(17,5)
            sample()
            now.return_value += .7
            raw_click(k,0x40,650)
            raw_click(k,0x100)
            sample()
            raw_click(k,0x40)
            fg.return_value = 44
            sample()
            assert not k.raw
            fg.return_value = 42
            sample(5)
            sample()
            assert r.play.toggle.call_count==3
            print('PASS exact shortcuts, unrelated, stale, lost focus and already-held guards')

            r.pad.bind_key('鼠标','menu',0x206)
            sample()
            sample(6)
            sample()
            sample(17)
            raw_click(k,0x100)
            sample()
            assert r.play.toggle.call_count==4
            r.pad.desktop = False
            sample(17,6)
            assert not k.raw and not k.pulse
            r.pad.desktop = True
            with patch.object(h,'watch_buttons',return_value=False):
                sample()
                sample(17,6)
                sample(17,6)
            assert r.play.toggle.call_count==5
            print('PASS Ctrl+forward, disabled input and polling fallback')
    finally:
        k.close()
    assert not k.window and not k.raw


if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        replay(Path(tmp)/'controls.json')
