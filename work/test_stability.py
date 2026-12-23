"""本地小地图实录加亮度变换，奖励使用模拟文字，不接触个人进度或桌面。"""
import math
from dataclasses import replace
from queue import Queue
from types import SimpleNamespace
import numpy as np
from PIL import Image
from preview_ui import create
from test_bar import labels, click
from test_chest_ocr import frame
from atlas_data import BY_ID
from capture import capture_problem, fit_map
from locator import Fix, Locator, compass
from task_tracker import Tracker


def low_light(city):
    loc = Locator(city)
    for src,xy in [(Image.open('work/live.png'),(2081,490)),
                   (Image.open('work/sample.png').crop((95,47,287,239)),(2019,727))]:
        for angle in (0,35,78,187):
            original = src.convert('L').rotate(angle,Image.Resampling.BILINEAR)
            expected = compass(original)
            assert expected is not None
            for contrast,offset in ((.45,0),(.32,0),(.25,104),(.2,170)):
                gray = original.point(lambda v:v*contrast+offset)
                actual = compass(gray)
                assert actual is not None and abs((actual-expected+45)%90-45)<=1
                assert not capture_problem(gray)
                loc.last = None
                fix = loc.locate(gray)
                assert fix and math.dist((fix.x,fix.y),xy)<3,(angle,contrast,fix)
        screen = Image.new('L',(420,320),118)
        screen.paste(src.convert('L').point(lambda v:v*.3+90).resize((211,211)),(round(95*1.1),round(47*1.1)))
        fitted = fit_map(screen,(0,0,1920,1080))
        assert fitted and abs(fitted[0]-1.1)<.015,fitted
    rng = np.random.default_rng(21)
    for _ in range(20):
        noise = Image.fromarray(rng.integers(72,89,(192,192),dtype=np.uint8))
        assert compass(noise) is None
    for level in (0,90,255):
        assert compass(Image.new('L',(192,192),level)) is None
    print('PASS 32 dark/gray rotations and positions, low-contrast HUD scale, flat and noise rejection')


def precious(spots):
    rows = ['反应釜晶体 ×20','盎司 ×4,000','声望 ×40']
    paid = frame(loot=rows)
    start = frame('开启宝箱')
    before = [frame(),frame()]
    pose = Fix(1391,1723,0,.76)
    n = BY_ID['LC1002']
    def replay(at,events,points=spots,tier=None):
        tracker = Tracker(points)
        hits = []
        for i,event in enumerate(events):
            result = tracker.feed(event,at,False,10+i*.26,set(hits),tier if event[2] else None)
            if result:
                hits.append(result[0])
        return hits
    for dx in (-1,0,1):
        p = replace(pose,x=pose.x+dx)
        assert replay(p,before+[paid]*3)==[n]
        assert replay(p,[start]+[frame(loot=[line]) for line in rows])==[n]
        assert replay(p,before+[frame(loot=rows[:1]),frame(loot=rows[1:]),paid])==[n]
        for bad in (rows[:1],rows[1:],['反应釜晶体','盎司','声望'],
                    [rows[0],'盎司 ×2000',rows[2]],['反应釜晶体 ×10',*rows[1:]],
                    [*rows[:2],'声望 ×200']):
            wrong = frame(loot=bad)
            assert not replay(p,[start,wrong])
            assert not replay(p,before+[wrong]*3)
        assert not replay(p,before+[frame(banner='任务完成',loot=rows),paid,paid])
        assert not replay(p,before+[paid]*3,tier=1)
        assert not replay(p,[paid]+before+[paid]*3)
    assert not replay(pose,before+[paid]*2,{n:spots[n],42:replace(spots[n],x=1392)})
    assert not replay(Fix(1845,1168,0,.83),before+[paid]*3)
    for pos,code in [(Fix(1704,554,0,.78),'LC0501'),(Fix(991,1098,0,.76),'LC0901')]:
        assert len(Tracker(spots).near_chests(pos,False))==2
        assert replay(pos,[start,paid])==[BY_ID[code]]
        assert replay(pos,before+[paid]*2,tier=2)==[BY_ID[code]]
        assert not replay(pos,[start,frame(loot=rows[:2])])
    print('PASS precious OCR, split amounts, mixed neighbors, conflict, stale, same tier and lock')


def tips(r):
    r.live = r.ui.expanded = True
    r.reader = SimpleNamespace(results=Queue(),failed=True,busy=True,close=lambda:None)
    r.read_tasks(42)
    r.read_tasks(42)
    assert r.ui.issues==['OCR']
    r.render()
    words = ''.join(labels(r))
    assert '简体中文 OCR' in words and '灵动岛指路' in words and '手柄标记' in words
    def check_width():
        for item in r.cv.find_all():
            if r.cv.type(item)=='text' and r.p(76)<r.cv.coords(item)[1]<r.p(164):
                assert r.cv.bbox(item)[2] < r.p(368),r.cv.itemcget(item,'text')
    check_width()
    click(r,330,96)
    r.read_tasks(42)
    assert not r.ui.issues and '当前目标' in labels(r)
    black = Image.new('L',(192,192))
    white = Image.new('L',(192,192),252)
    for im in [black]*7+[None]+[black]*7+[white]*7+[Image.open('work/live.png')]:
        r.check_picture(im)
    assert not r.ui.issues
    for im,word in [(black,'无边框全屏'),(white,'Windows HDR')]:
        for _ in range(10):
            r.check_picture(im)
        assert len(r.ui.issues)==1
        r.render()
        check_width()
        assert word in ''.join(labels(r))
        click(r,330,96)
    assert not r.ui.issues and not r.done
    print('PASS one-time OCR and sustained black/overexposure guidance, recovery, no screen capture')


if __name__=='__main__':
    r,g,tmp = create()
    try:
        low_light(r.city)
        precious(r.plan.spots)
        tips(r)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
