"""仅使用本地地图和临时进度。模拟静止、复核与窗口失焦，不读桌面。"""
from dataclasses import replace
from pathlib import Path
from queue import Queue
from types import SimpleNamespace
from unittest.mock import Mock, patch
import time
from PIL import Image, ImageDraw, ImageFont
from preview_ui import create
import capture
from test_task_reader import sample
from task_reader import Reader, RegionCache
from offline_ocr import OfflineOCR
from task_tracker import Tracker, CHEST_ACTION, clean, chest_loot, STANDARD
from atlas_data import BY_ID
from locator import Fix
from quests import QIDS

POSE = Fix(1376,532,0,.78)
BOX = BY_ID['FC0304']
LOOT = ['反应釜晶体 ×10','盎司 ×2,000','声望 ×20']


def frame(button='',banner='',loot=()):
    return [[],[banner] if banner else [],list(loot),[button] if button else []]


def rules(spots):
    prompt = frame('F 开启宝筘')
    paid = frame(loot=LOOT)
    assert not chest_loot(['金司','盗司','反应金晶体','金币×1000','盗贼×2000'])
    assert chest_loot(['金司×1000','盗司×2000']) is None
    for label in ('金司','盗司'):
        rows = ['反应金晶体 ×10',label+' ×2,000','声望 ×20']
        assert chest_loot(rows)==STANDARD
        tracker = Tracker(spots)
        assert not tracker.feed(prompt,POSE,False,1,set())
        assert tracker.feed(frame(loot=rows),POSE,False,2,set())[0]==BOX
        assert not tracker.feed(frame(loot=rows),POSE,False,3,{BOX})
    for pose in [None,replace(POSE,score=.49),replace(POSE,x=1383)]:
        t = Tracker(spots)
        assert not t.feed(prompt,pose,False,1,set())
        assert not t.feed(paid,POSE,False,2,set())
    for f in [frame(),frame('开启保险箱'),frame('开启锁箱'),frame('查看宝箱'),frame('未开启宝箱'),
              frame('开启宝箱',loot=LOOT)]:
        t = Tracker(spots)
        assert not t.feed(f,POSE,False,1,set())
        assert not t.feed(paid,POSE,False,2,set())
    for f,pose,under,at in [(paid,POSE,True,2),(paid,POSE,False,8.1),(paid,replace(POSE,x=1420),False,2),
                            (frame(loot=LOOT[:1]),POSE,False,2),
                            (frame(loot=['盎司 ×1500','声望 ×30']),POSE,False,2),
                            (frame(loot=['反应釜晶体 ×20','盎司 ×15,000']),POSE,False,2),
                            (frame(banner='任务完成',loot=LOOT),POSE,False,2)]:
        t = Tracker(spots)
        assert not t.feed(prompt,POSE,False,1,set())
        assert not t.feed(f,pose,under,at,set())
    t = Tracker(spots)
    assert not t.feed(prompt,POSE,False,1,set())
    assert t.feed(frame(loot=['盎司','声望']),None,False,2,set())[0]==BOX
    assert not t.feed(paid,POSE,False,3,set())
    for pose in [Fix(2065,752,229,.68),Fix(2066,752,232,.66)]:
        t = Tracker(spots)
        assert len(t.near_chests(pose,False))==3
        assert not t.feed(prompt,pose,False,1,set())
        assert not t.feed(frame(loot=LOOT[:2]),pose,False,2,set())
        assert t.feed(paid,pose,False,2.4,set())[0]==BY_ID['FC0506']
        assert not t.feed(prompt,pose,False,3,set())
        assert not t.feed(frame(loot=['反应釜晶体×5','盎司×1000','声望×10']),pose,False,4,set())
    t = Tracker({BOX:spots[BOX],1:replace(spots[BOX],x=1377)})
    assert not t.feed(prompt,POSE,False,1,{1})
    assert not t.feed(paid,POSE,False,2,{1})
    t = Tracker(spots)
    for typo in ('开箱快东','开箱乐','开箱快快乐'):
        assert t.identify(['任务完成',typo],POSE,False)==QIDS['ER0801'],typo
    assert len(t.titles('开箱快东',{'开箱快乐':1,'开箱快车':2}))==2
    assert t.identify(['故障电冈已关闭'],Fix(1248,1691,288,.66),False)==BY_ID['PG1003']
    assert not t.identify(['故障电冈已关闭'],None,False)
    print('PASS stale, missing, conflicting and oversized loot, measured offsets, neighbors, text ambiguity')


def replay(r,g,pose,events,expected,jitter=0,stop=''):
    r.manual(None)
    r.save([])
    r.live = True
    r.reader = SimpleNamespace(busy=False,failed=False,results=Queue(),close=lambda:None)
    r.reader.submit = lambda parts,meta:r.reader.results.put((parts,meta))
    win = SimpleNamespace(GetForegroundWindow=lambda:42,GetClassName=lambda _:'UnrealWindow',
                          GetWindowText=lambda _:' 白 银 之 城 ',GetClientRect=lambda _:(0,0,1920,1080),
                          ClientToScreen=lambda *_:(0,0))
    def locate(image):
        r.locator.candidate = far if reviewing else None
        if not reviewing:
            r.locator.last = far if jumped else pose
            return r.locator.last
    def regions(covers,include_safe=False,*,skip=()):
        # 这里回放已读出的文字，实际采集范围另用 task_regions 检查。
        assert 2 not in skip and 3 not in skip
        if current[3]:
            assert include_safe
        return current[:4 if include_safe else 3]
    far = replace(pose,x=pose.x+120)
    with patch.dict(g,gui=win,capture=lambda:im,task_regions=regions,HAS_TEMPLATES=False), \
            patch.object(r.locator,'track',side_effect=locate),patch.object(r,'render'), \
            patch.object(r,'dock'),patch('time.monotonic') as clock,patch.object(r,'observe') as obs:
        for i,current in enumerate([frame(),events[0]]+[frame()]*jitter+[events[1]]*3):
            clock.return_value = 100+i*.36
            reviewing = 2<=i<2+jitter
            jumped = i>=2+jitter and stop=='jump'
            im = Image.new('RGB',(192,192),20+i if reviewing else 1+int(jumped))
            if i==2 and stop=='blur':
                im = None
            r.tick()
            r.root.after_cancel(r.tick_job)
            r.tick_job = None
            assert r.status!='截取失败',getattr(r,'problem','')
            if reviewing:
                assert r.status=='复核位置' and (r.tracker.lock or r.tracker.chest)
        obs.assert_not_called()
    assert r.done==expected and len(r.history)==len(expected),(r.done,expected,r.history)
    r.manual(None)


def stationary(r,g):
    cases = [(POSE,(frame('开启宝箱'),frame(loot=LOOT)),BOX),
             (Fix(1174,1556,339,.81),(frame('撬锁'),frame(banner='撬锁成功')),BY_ID['SF1001']),
             (Fix(2093,1125,146,.79),(frame('输入密码'),frame(banner='密码正确')),BY_ID['SF0102'])]
    for pose,events,n in cases:
        for jitter in (0,1,2):
            replay(r,g,pose,events,[n],jitter)
        replay(r,g,pose,events,[],1,'jump')
        replay(r,g,pose,events,[],0,'blur')
    replay(r,g,POSE,(frame(),frame(banner='任务完成 开箱快乐')),[QIDS['ER0801']])
    print('PASS static minimaps, 1/2 review frames, teleport, blur, no templates, no duplicates')


def scan_areas(r,g):
    calls = []
    def read(hwnd,pos,size,out,covers):
        calls.append(out)
        return Image.new('L',out)
    def scan(pose):
        r.fix,r.next_scan = pose,0.
        calls.clear()
        r.reader.submit.reset_mock()
        r.schedule_scan(42,100.)
        r.reader.submit.assert_called_once()
        parts = r.reader.submit.call_args.args[0]
        assert calls==[part.size for part in parts if part is not None]
        return tuple(i for i,part in enumerate(parts) if part is not None)
    def at(n):
        s = r.plan.spots[n]
        return Fix(round(s.x),round(s.y),0,.76)

    with patch.object(r,'reader',Mock()),patch.object(r,'tracker',Tracker(r.plan.spots)) as t, \
            patch.dict(g,gui=SimpleNamespace(GetForegroundWindow=lambda:42),HAS_TEMPLATES=False), \
            patch.multiple(capture,game=lambda:(42,1920,1080,1.),read_region=read):
        for key in ('BC0104','BC0105','BC0106','BC0107','FC0101'):
            assert scan(at(BY_ID[key]))==(2,3),key
            assert calls==[(340,474),(325,218)]
        assert scan(POSE)==(2,3)
        assert scan(Fix(1174,1556,339,.81))==(1,2,3)
        assert 1 in scan(Fix(2093,1125,146,.79))
        for n in r.plan.grid_near:
            if not r.plan.spots[n].underground:
                assert 1 in scan(at(n))
        for n in t.puzzles:
            with patch.object(r,'under',r.plan.spots[n].underground):
                assert scan(at(n))[:3]==(0,1,2)
                assert abs(r.next_scan-100.16)<1e-6
        for pose in (Fix(1871,1622,0,.73),Fix(1856,1165,4,.654)):
            assert scan(pose)[:3]==(0,1,2)
        assert scan(at(BY_ID['LC1002']))==(0,1,2,3)
        t.tracking(['市民差事 开箱快乐'],99.5,set())
        assert t.last_goal and not t.current and scan(POSE)==(0,1,2,3)
        t.tracking(['市民差事 开箱快乐'],99.8,set())
        assert t.current==QIDS['ER0801'] and scan(POSE)==(0,1,2,3)
    print('PASS actual crop calls, nearby chests, locks, paired grids, wall, scene and pending task title')


def cache_slots():
    cache = RegionCache()
    parts = [Image.new('L',(32,32),120) for _ in range(4)]
    old = [['旧任务'],['旧横幅'],['奖励'],['交互']]
    skip,thumbs = cache.check(parts,1.)
    cache.merge(parts,old,skip,thumbs,1.)
    short = [None,None,*parts[2:]]
    skip,thumbs = cache.check(short,1.1)
    assert cache.merge(short,old,skip,thumbs,1.1)==[[],[],*old[2:]]
    assert set(cache.slots)=={2,3}
    skip,thumbs = cache.check(parts,1.2)
    assert skip=={2,3}
    assert cache.merge(parts,[['新任务'],[],[],[]],skip,thumbs,1.2)==[['新任务'],[],*old[2:]]
    print('PASS full to chest-only to full within cache lifetime, no stale title or banner')


def two_regions(reader):
    parts = [None,None,sample((340,474),LOOT[:2]),sample((325,218),['开启宝箱'])]
    reader.submit(parts,4)
    windows,seq = reader.results.get(timeout=6)
    assert seq==4 and reader.engine=='Windows'
    offline = OfflineOCR()
    for rows in (windows,offline.recognize(parts)):
        assert rows[:2]==[[],[]] and CHEST_ACTION.search(clean(''.join(rows[3])))
        assert chest_loot(rows[2])=={'晶体':10,'盎司':2000},rows
    assert offline.recognize([None]*4)==[[],[],[],[]]
    print('PASS Windows and ONNX retain reward and button slots with two omitted areas')


def windows_ocr(r):
    r.save([])
    rd = Reader('Windows')
    try:
        limit = time.monotonic()+10
        while rd.busy:
            assert not rd.failed and time.monotonic()<limit
            time.sleep(.02)
        two_regions(rd)
        sizes = [(528,360),(760,380),(340,474),(325,218)]
        for i,lines in enumerate([frame('开启宝箱'),frame(loot=LOOT),frame(loot=LOOT)]):
            parts = [sample(size,rows) for size,rows in zip(sizes,lines)]
            rd.submit(parts,i)
            regions,at = rd.results.get(timeout=6)
            r.apply_text(regions,POSE,False,at)
            assert r.done==([BOX] if i else []),(regions,r.done)
        assert len(r.history)==1 and r.history[0][1]=='开箱文字奖励'
        print('PASS Windows OCR to progress, exactly one entry')
        for path in [Path('work/p0.png'),Path('work/reward_sample/11541_110107_1_p.png')]:
            if not path.exists():
                continue
            im = Image.new('L',sizes[3],200)
            im.paste(Image.open(path),(30,8))
            rd.submit(parts[:3]+[im],0)
            text = clean(''.join(rd.results.get(timeout=6)[0][3]))
            assert CHEST_ACTION.search(text),text
            print('PASS actual interaction crop',path.name,text)
        original = Path('work/reward_sample/11541_110107_1_p.png')
        if original.exists():
            im = Image.new('RGB',sizes[3],(45,45,45))
            im.paste(Image.open(original).resize((106,170)),(54,27))
            rd.submit(parts[:3]+[im.convert('L')],0)
            text = clean(''.join(rd.results.get(timeout=6)[0][3]))
            assert CHEST_ACTION.search(text),text
            print('PASS scaled RGB interaction over dark background',text)
        for level in (185,200,210):
            reward = Image.new('L',sizes[2],level)
            draw = ImageDraw.Draw(reward)
            for j,label in enumerate(['反应釜晶体 ×10','盎司 ×2000','声望 ×20','开启宝箱']):
                draw.text((76,70+42*j),label,fill=251,stroke_width=1,stroke_fill=78,
                          font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',21))
            rd.submit(parts[:2]+[reward],0)
            text = clean(''.join(rd.results.get(timeout=6)[0][2]))
            assert '盎司' in text and '声望' in text,text
        print('PASS outlined Chinese text on bright backgrounds')
    finally:
        rd.close()


if __name__=='__main__':
    r,g,tmp = create()
    try:
        rules(r.plan.spots)
        cache_slots()
        scan_areas(r,g)
        stationary(r,g)
        windows_ocr(r)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
