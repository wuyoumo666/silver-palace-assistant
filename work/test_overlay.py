"""独立窗口验证拖动、吸附、任务栏、区域名及关闭探查后的识别边界。"""
import json
from unittest.mock import patch
import win32api
import win32con as wc
import win32gui as gui
from PIL import Image
from preview_ui import create
from atlas_data import BY_ID
from gamepad import Controls
from locator import Fix
from navigation import district
from capture import map_box
from test_bar import click


def options(r,g):
    assert r.pad.region and r.pad.chests and r.pad.position is None
    r.ui.expanded = True
    r.render()
    click(r,88,201)
    assert r.ui.page=='显示'
    click(r,548,268)
    click(r,90,339)
    click(r,548,410)
    assert not r.hud
    click(r,503,508)
    saved = Controls(r.pad.path)
    assert not saved.region and not saved.chests and saved.theme=='light'
    click(r,403,508)
    click(r,548,410)
    click(r,548,339)
    saved = Controls(r.pad.path)
    assert saved.region and not saved.chests and saved.theme=='dark' and r.hud
    click(r,45,28)
    assert r.ui.expanded and r.ui.page=='首页'
    r.live = True
    r.ui.return_bar()
    r.status = '已定位'
    r.fix = Fix(2065,752,229,.68)
    r.render()
    assert r.current_area()=='福荣区' and not r.boxes
    assert all(district(round(x/2),round(y/2))==r.areas[i] for _,x,y,t,i,u in r.points if not u)
    assert district(0,0)==''
    with patch.object(r,'observe') as obs,patch.object(r,'read_tasks') as tasks, \
            patch.object(r.locator,'track',return_value=r.fix):
        frame = Image.open('work/currentmini.png')
        for _ in range(2):
            tasks.reset_mock()
            r.process_frame(frame,42)
            obs.assert_not_called()
            tasks.assert_called_once_with(42)
    r.plan.selected=set(r.plan.categories)
    r.render()
    assert r.boxes and all(n not in r.plan.chests for _,n,*_ in r.boxes)
    pose=Fix(1248,1691,288,.66)
    grid=BY_ID['PG1003']
    with patch.object(r.tracker,'feed',return_value=(BY_ID['SF0102'],'密码箱解锁成功')):
        r.apply_text([],pose,False,1)
        assert not r.done
    for t in (2,2.5):
        r.apply_text(([],['故障电网已关闭'],[]),pose,False,t)
    assert r.done==[grid] and r.plan.pinned is None
    r.toggle_option('chests')
    r.ui.chests()
    r.render()
    assert r.boxes[0][1] in r.plan.chests
    r.manual(None)
    r.ui.return_bar()
    r.ui.expanded=False
    r.render()
    print('PASS 293 surface chests, switches, persistence, no chest scan or lock record, puzzle recognition')


def windows(r,g):
    root=r.root
    left=win32api.GetSystemMetrics(76)+win32api.GetSystemMetrics(78)+160
    root.geometry(f'+{left}+20')
    g['show_desktop'](root)
    root.update()
    hwnd=r.play.panel()
    with patch.object(g['messagebox'],'askyesno',return_value=False) as ask:
        root.tk.call(root.protocol('WM_DELETE_WINDOW'))
        click(r,360,32)
        r.escape(None)
        assert ask.call_count==3 and not r.closing and root.winfo_exists()
    root.geometry(f'+{left}+20')
    root.update()
    r.minimize()
    root.update()
    assert gui.IsIconic(hwnd) and r.minimized
    gui.ShowWindow(hwnd,wc.SW_RESTORE)
    root.update()
    assert not gui.IsIconic(hwnd) and not r.minimized
    print('PASS canceled WM_CLOSE, X, Escape, taskbar minimize and restore')
    r.live=True
    r.status='已定位'
    r.fix=Fix(2210,585,270,.71)
    r.frame_rect=(left,0,1600,1000)
    r.play.focus(gui.GetForegroundWindow())
    r.render()
    hud=r.guide
    surface=hud.surface
    h=surface.hwnd
    mx,my,mw,mh=map_box(r.frame_rect)
    x1,y1,x2,y2=hud.bounds
    assert x1>mx+mw+round(mw*.45) and x1==left+(1600-(x2-x1))//2
    assert y1==round(10*1600/1920) and y2<=round(60*1600/1920) and hud._is_centered_anchor()
    assert '福荣区' in hud._head_args[1]
    assert gui.SendMessage(h,wc.WM_MOUSEACTIVATE,0,0)==3
    def send(msg,x,y):
        gui.SendMessage(h,msg,0,(x&65535)|((y&65535)<<16))
    def drag(x,y):
        start=gui.GetWindowRect(h)
        send(wc.WM_LBUTTONDOWN,15,15)
        send(wc.WM_MOUSEMOVE,x-start[0]+15,y-start[1]+15)
        assert gui.GetWindowRect(h)==hud.bounds and hud.bounds[:2]==(x,y)
        send(wc.WM_LBUTTONUP,15,15)
        hud.pointer()
        assert gui.GetWindowRect(h)==hud.bounds
    drag(left+4,32)
    assert hud.bounds[2]<mx and r.pad.position=='left' and not hud._is_centered_anchor()
    drag(mx+mw+8,my)
    assert r.pad.position is not None and hud.bounds[0]>=mx+mw+round(mw*.45)
    drag(left+600,25)
    assert r.pad.position is None and hud._is_centered_anchor() and hud.bounds==(x1,y1,x2,y2)
    assert Controls(r.pad.path).position is None
    drag(left+840,430)
    assert hud.bounds[:2]==(left+840,430)
    assert Controls(r.pad.path).position==r.pad.position
    with patch.object(r.play,'toggle') as toggle:
        send(wc.WM_LBUTTONDOWN,21,21)
        send(wc.WM_LBUTTONUP,21,21)
        hud.pointer()
        toggle.assert_called_once()
    a,b,c,d=surface.minus
    send(wc.WM_LBUTTONDOWN,(a+c)//2,(b+d)//2)
    send(wc.WM_LBUTTONUP,(a+c)//2,(b+d)//2)
    hud.pointer()
    assert gui.IsIconic(hwnd) and not hud.bounds
    gui.ShowWindow(hwnd,wc.SW_RESTORE)
    root.update()
    assert not r.minimized
    print('PASS game HUD click, drag, left rail, saved location, minimize and restore')
    with patch.object(g['messagebox'],'askyesno',return_value=True):
        r.request_close()
    assert not gui.IsWindow(h)
    print('PASS confirmed shutdown, HUD destroyed')


if __name__=='__main__':
    r,g,tmp=create()
    try:
        options(r,g)
        windows(r,g)
        g['capture'].assert_not_called()
    finally:
        if not r.closing:
            r.root.destroy()
        tmp.cleanup()
