"""在福荣区三箱实测位置回放遮挡、通过和有未开邻箱的情况。"""
import sys,json
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image,ImageDraw
sys.path.insert(0,'outputs')
from locator import BASE,Fix,nearby
from observations import Observer,ICON

city=Image.open(BASE/'city.png')
points=json.loads((BASE/'chests.json').read_text('utf8'))['points']
p=Fix(2065,752,229,.68)
q=Fix(2066,752,232,.66)
opened=[102000,102025,104010]
absent=Image.open('work/afterprompt.png')
prompt=Image.open('work/recent.png')
arrow=Image.open('work/aftermini.png').convert('RGB')
mask=Image.new('L',(192,192))
ImageDraw.Draw(mask).ellipse((83,83,108,108),fill=255)

def scene(f,icon=None,cover=False,offset=(0,0)):
    view=city.crop((f.x-54,f.y-54,f.x+54,f.y+54))
    view=view.resize((160,160)).rotate(-f.angle,Image.Resampling.BILINEAR)
    frame=Image.new('RGB',(192,192))
    frame.paste(view,(16,16))
    if icon:
        row=next(row for row in nearby(f,points,set(),False) if row[1]==icon)
        x,y=round(83.5+row[2]*80/54),round(83.5+row[3]*80/54)
        frame.paste(ICON,(x+offset[0],y+offset[1]),ICON)
    frame.paste(arrow,(0,0),mask)
    if cover:
        ImageDraw.Draw(frame).rectangle((65,65,125,125),fill=(245,245,245))
    return frame

def replay(frames,hidden=()):
    result=list(hidden)
    ob=Observer(city,points)
    with patch('observations.time.monotonic') as ts:
        for i,(image,f,pr) in enumerate(frames):
            ts.return_value=30+i*.12
            result=ob.update(image,f,set(),result,pr)
    return result

def still(f,pr=absent,**kwargs):
    return [(scene(f,**kwargs),f,pr)]*27

def integration():
    from preview_ui import create
    r,g,tmp=create()
    def click(x,y):
        r.press(SimpleNamespace(x=x*r.scale,y=y*r.scale))
    def labels():
        return [r.cv.itemcget(i,'text') for i in r.cv.find_all() if r.cv.type(i)=='text']
    try:
        assert not r.live and r.ui.page=='首页'
        click(310,30)
        click(272,255)
        assert r.ui.page=='更多' and r.filtering
        with patch.object(g['messagebox'],'askyesno',return_value=False):
            click(495,520)
        g['capture'].assert_not_called()
        click(55,29)
        click(272,255)
        assert '离线地图' in labels()
        click(490,320)
        assert not r.ui.page and not r.live
        r.live=True
        r.hud=False
        r.status='已定位'
        r.fix=p
        r.inferred=[102000]
        frame=scene(p)
        g['capture']=lambda *args,**kw:absent
        with patch('time.monotonic') as clock:
            for i in range(17):
                clock.return_value=40+i*.12
                r.observe(frame)
            r.render()
            assert set(json.loads(g['AUTO'].read_text()))==set(opened)
            assert '疑似已开 2 只' in labels()
            assert not r.done and not g['SAVE'].exists()
            assert not set(opened).intersection(row[1] for row in r.boxes)
            click(225,526)
            click(422,235)
            click(51,31)
            assert not r.filtering and set(opened)<=set(row[1] for row in r.boxes)
            r.inferred=[]
            r.observer=Observer(r.city,r.points)
            for i in range(16):
                clock.return_value=52+i*.12
                r.observe(frame)
            clock.return_value=59
            r.render()
            assert '请退开几步' in labels()
            r.save(opened)
            r.render()
            assert not set(opened).intersection(row[1] for row in r.boxes)
            assert not r.inferred
            click(205,565)
            assert not r.live and not r.observer.group_clear
        print('PASS isolated radar startup, opt-in, two inferred, hide/show, obstruction hint and confirmed records')
    finally:
        r.root.destroy()
        tmp.cleanup()

if __name__=='__main__':
    print('prior state, two missing',replay(still(p),[102000]),flush=True)
    assert set(replay(still(p),[102000]))==set(opened)
    # 最近一只被箭头挡住，旧记录为空时要等走开几步才有足够信息。
    away=Fix(2063,752,229,.68)
    assert set(replay(still(q)[:5]+still(p)))=={102025,104010}
    assert set(replay(still(q)[:5]+still(p)+still(away)))==set(opened)
    assert not replay(still(p)[:5])
    assert not replay(still(p,prompt))
    assert not replay(still(p,None))
    assert not replay(still(p,cover=True))
    assert not replay(still(Fix(p.x,p.y,p.angle,.55)))
    assert not replay([still(Fix(x,p.y,p.angle,.75))[0] for x in range(2059,2079)])
    for n in opened:
        for delta in [(0,0),(-1,0),(0,1),(1,0),(0,-1),(2,0),(-2,0),(0,-2),(0,2)]:
            assert n not in replay(still(p,icon=n,offset=delta)),(n,delta)
            assert n not in replay(still(away,icon=n,offset=delta)),(n,delta)
    print('PASS three close chests, walk-by, blocked, weak, prompt, missing frame and unclaimed neighbors')
    integration()
