"""手柄、透明提示和实时快捷操作回放。只用测试窗口和临时进度。"""
import time
from types import SimpleNamespace
from unittest.mock import patch
from preview_ui import create
from gamepad import DEFAULT, BUTTONS, Controls, XInput
from locator import Fix
from atlas_data import BY_ID
from quests import QIDS
from guide import Island, compose
from island import HEAD_H, AMBER, AMBER_HI
from PIL import ImageColor

r,g,tmp=create()
pad=r.pad
play=r.play
p=Fix(1248,1691,288,.66)
box,grid=BY_ID['FC1013'],BY_ID['PG1003']

def click(x,y):
    assert r.ui.hit(x,y),(x,y)
    r.press(SimpleNamespace(x=x*r.scale,y=y*r.scale))

drawn=[]
draw_label=Island.label

def record(ui,d,x,y,text,*args,**kwargs):
    drawn.append(text)
    return draw_label(ui,d,x,y,text,*args,**kwargs)

def labels():
    assert not r.cv.find_all() and r.guide.body is not None
    return drawn+[r.guide.key[0].partition('   ')[0]]

def preferences():
    assert r.ui.page=='首页' and not r.live and not pad.path.exists()
    assert int(r.cv['height'])==r.p(r.ui.BAR)
    click(310,30)
    assert r.ui.expanded
    click(92,258)
    assert r.ui.page=='手柄'
    pad.listen(0)
    click(435,152)
    assert pad.edit=='map'
    pad.listen(BUTTONS['A'])
    pad.listen(0)
    assert pad.edit=='map' and pad.keys['map']==DEFAULT['map']
    pad.listen(DEFAULT['undo'])
    pad.listen(0)
    assert pad.edit=='map' and '冲突' in pad.message
    pad.listen(0x300)
    pad.listen(0)
    assert '冲突' in pad.message
    alt=BUTTONS['R3']|BUTTONS['LT']
    pad.listen(alt)
    pad.listen(BUTTONS['R3'])
    pad.listen(0)
    assert not pad.edit and pad.keys['map']==alt
    click(62,29)
    click(88,201)
    assert r.ui.page=='显示'
    click(410,83)
    saved=Controls(pad.path)
    assert saved.keys==pad.keys and saved.mode=='仅箭头'
    click(62,29)
    click(92,258)
    click(557,152)
    assert pad.keys['map']==0
    click(387,99)
    assert pad.keys==DEFAULT
    click(535,99)
    assert not pad.enabled and not Controls(pad.path).enabled
    click(535,99)
    click(62,29)
    click(88,201)
    click(319,87)
    assert Controls(pad.path).mode=='精简'
    click(62,29)
    assert r.ui.page=='首页'
    click(286,259)
    click(341,88)
    click(41,32)
    assert r.ui.page=='更多'
    click(37,32)
    assert r.ui.page=='首页' and not r.done and not g['SAVE'].exists()
    print('PASS settings, reopen, conflict, key capture, disabled, reset, no progress changes')

def device():
    xi=XInput()
    def fake(i,buf):
        if i!=2:return 1167
        buf.raw=bytes(4)+bytes([0x00,0x13,170,169])+bytes(8)
        return 0
    xi.get=fake
    assert xi.read()==0x11300 and xi.port==2
    xi.get=lambda i,b:1167
    assert xi.read() is None and xi.port is None
    pad.feed(0,.1,box,None)
    assert pad.feed(DEFAULT['map'],.13,box,None)=='map'
    assert not pad.feed(DEFAULT['map'],.2,box,None)
    assert not pad.feed(0x300,.25,box,None)
    assert not pad.feed(DEFAULT['map'],.29,box,None)
    pad.reset()
    mark=DEFAULT['mark']
    assert not pad.feed(mark,1,box,None)
    assert not pad.feed(mark,2.2,box,None)
    pad.feed(0,2.3,box,None)
    for m,t,key in [(mark,3,box),(mark,3.8,box),(mark,4.1,grid),(mark,5.2,grid),
                    (0,6,box),(mark,6.1,box),(None,6.5,box),(mark,8,box)]:
        assert pad.feed(m,t,key,None) is None
    print('PASS trigger threshold, device reconnect, no mid-hold target substitution')

def press(key,t,hold=.16):
    drawn.clear()
    mask=pad.keys[key]
    play.check(0,t)
    play.check(mask,t+.01)
    play.check(mask,t+hold)
    play.check(mask,t+hold+.02)
    play.check(0,t+hold+.03)

def replay():
    r.ui.chests()
    r.manual(p)
    r.live=True
    r.hud=True
    r.status='已定位'
    r.render()
    assert r.boxes[0][1]==box
    play.focus(42)
    r.frame_rect=(0,0,1920,1080)
    with patch('play.gui.GetForegroundWindow',return_value=42),patch.object(Island,'label',record), \
            patch.object(r.guide,'present'),patch.object(r.guide,'show',wraps=r.guide.show) as show:
        r.render()
        assert play.frame=='精简' and not r.cv.find_all() and '精工宝箱' in show.call_args.args[0]
        press('map',10)
        assert play.peek=='map' and '精工宝箱' in labels() and not r.ui.hits
        with patch('time.monotonic',return_value=17.3):play.expire()
        assert play.peek is None
        press('detail',24)
        assert play.peek=='detail' and '关闭故障电网' in labels() and not r.ui.hits
        press('detail',25)
        assert not play.peek
        press('mark',26,.35)
        assert not r.done
        press('mark',27,1.12)
        assert r.done==[grid,box] and r.linked=={grid} and not r.history
        play.check(0,28.5)
        play.check(pad.keys['undo'],28.6)
        play.focus(None)
        play.focus(42)
        play.check(pad.keys['undo'],30)
        assert r.done==[grid,box]
        press('undo',31,1.05)
        assert not r.done and not r.linked and box in r.keep
        press('skip',33)
        assert r.boxes[0][1]!=box and not r.done
        for i,mode in enumerate(('仅箭头','隐藏','精简')):
            press('view',34+i)
            assert play.mode==mode and play.frame==mode
            r.reward_until=0.
            r.update_guide()
            if mode=='仅箭头':
                assert show.call_args.args[0]==''
        r.plan.selected={'差事'}
        r.choose(QIDS['ER0801'])
        r.render()
        press('detail',39)
        assert '开箱快乐' in labels() and any('取货员' in x for x in labels())
        with patch('play.gui.GetForegroundWindow',return_value=43):
            press('mark',43,1.2)
            assert not r.done
    play.focus(None)
    r.render()
    assert r.ui.hits and r.root.attributes('-alpha')==1.
    r.manual(None)
    assert not r.live and play.job is None
    print('PASS mini map, auto close, guide, mark, undo, skip, modes, quest, focus loss')

def drawing():
    for scale in (.8,1.35,2.):
        for text in ('','精工宝箱   约 36 米','继续按住标记 · 政务公所办事指南'):
            head=Island(scale).header(text,20,-36)
            frame=compose(head,None,0.,not text)
            assert HEAD_H==44 and frame.mode=='RGBA' and frame.height==round(HEAD_H*scale)
            assert frame.width<=(300 if text else 44)*scale+2,(scale,frame.width,text)
            assert frame.getpixel((0,0))[3]==0
            badge=head.crop((0,0,head.height,head.height))
            colors={c for count,c in badge.getcolors(100000) if c[3]>240}
            for face in (AMBER,AMBER_HI):
                rgb=ImageColor.getrgb(face)
                assert any(max(abs(a-b) for a,b in zip(c,rgb))<=2 for c in colors), (scale,face)
            if not text:
                assert frame.tobytes()==head.tobytes()
                assert frame.getchannel('A').histogram()[0]>frame.width*frame.height/2
            else:
                assert 190<frame.getpixel((frame.width//2,round(scale*3)))[3]<255
    print('PASS transparent arrow, both arrow facets, translucent text background and hint widths')

try:
    preferences()
    device()
    replay()
    drawing()
    g['capture'].assert_not_called()
finally:
    r.root.destroy()
    tmp.cleanup()
