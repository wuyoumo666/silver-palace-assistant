"""回放实测小地图并在隔离窗口验证靠近弹图，不读桌面或个人进度。"""
from unittest.mock import patch
from PIL import Image
from preview_ui import create
from atlas_data import BY_ID
from locator import Fix
from island import Island
from guide import compose


def replay():
    r,g,tmp = create()
    p = r.play
    far = Fix(2058,490,90,.65)
    approach = Image.open('work/live.png')
    close = Image.open('work/currentmini.png')
    target = BY_ID['BC0415']
    try:
        r.ui.chests()
        r.live = True
        p.focus(42)
        r.frame_rect = (0,0,1600,1000)
        r.status = '已定位'
        with patch('play.gui.GetForegroundWindow',return_value=42), patch.object(r.guide,'present'), \
                patch('time.monotonic',return_value=0.) as clock, patch.object(r,'read_tasks'), patch.object(r,'observe'):
            def step(t,fix):
                clock.return_value = t
                p.expire()
                r.fix = fix
                r.status = '已定位' if fix else '未匹配'
                r.render()

            a,b = r.locator.locate(approach),r.locator.locate(close)
            assert (a.x,a.y,b.x,b.y)==(2081,490,2094,494)
            step(1,a)
            assert p.approach and not p.peek
            step(1.3,far)
            step(2,far)
            assert not p.peek and not p.previewed
            step(3,a)
            step(3.3,None)
            step(4,Fix(b.x,b.y,b.angle,.4))
            assert not p.peek and not p.approach
            print('PASS passing, obstructed map and weak match')
            with patch.dict(g,capture=lambda:close), patch('play.gui.GetClassName',return_value='UnrealWindow'), \
                    patch('play.gui.GetWindowText',return_value='SilverPalace'), \
                    patch('play.gui.GetClientRect',return_value=(0,0,1600,1000)), \
                    patch('play.gui.ClientToScreen',return_value=(0,0)):
                for t in (5,5.2,5.5):
                    clock.return_value = t
                    r.tick()
                    r.root.after_cancel(r.tick_job)
                    r.tick_job = None
            assert p.peek=='scene' and p.scene_id==target and r.guide.body
            assert not r.ui.hits
            step(11.6,b)
            step(13,b)
            assert not p.peek and not p.approach
            step(14,far)
            step(15,a)
            step(15.6,b)
            assert p.peek=='scene'
            p.execute('map',target,None,16)
            assert p.peek=='map' and r.guide.content[0]=='map'
            step(24,b)
            assert not p.peek
            print('PASS actual tick, static map, timeout, re-entry and manual override')
            for mode in ('隐藏','仅箭头'):
                p.mode = mode
                step(25,far)
                step(26,b)
                step(27,b)
                assert not p.peek
            p.mode = '精简'
            pair = [BY_ID[key] for key in ('PG0501','FC0504')]
            for i,n in enumerate(pair):
                r.choose(n)
                pose = Fix(2209,585,272,.7)
                step(30+2*i,pose)
                assert not p.peek
                step(31+2*i,pose)
                assert p.peek=='scene' and p.scene_id==n
                assert r.guide.content[2]==(n,) and r.guide.body
                for scale in (.9,1.35,2):
                    ui = Island(scale)
                    body = ui.scene(r)
                    head = ui.header('精工宝箱   约5米',4,2)
                    assert compose(head,body,1,False).height<=250*scale+2
            with patch('island.photo',side_effect=OSError):
                assert Island(1).scene(r) is None
            p.focus(None)
            assert not p.peek and not r.guide.body and not p.approach
            assert not r.done and not r.inferred and not g['SAVE'].exists()
            g['capture'].assert_not_called()
            print('PASS adjacent puzzle and chest, modes, scaling, missing image, focus, unchanged records')
    finally:
        r.root.destroy()
        tmp.cleanup()


if __name__=='__main__':
    replay()
