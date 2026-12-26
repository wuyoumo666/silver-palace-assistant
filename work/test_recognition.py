"""以实测偏移位置重放奖励延迟、分帧、邻箱、遮挡和诊断记录。"""
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from preview_ui import create
from test_chest_ocr import BOX, POSE, LOOT, frame
from atlas_data import BY_ID
from diagnostics import RecognitionLog
from observations import Observer, HAS_TEMPLATES
from locator import Fix
from task_tracker import Tracker
from quests import QIDS

START = frame('开启宝箱')
SAFE = Fix(1174,1556,339,.81)
CODE = Fix(2093,1125,146,.79)
GRID = Fix(1248,1691,288,.66)
PAIR = Fix(2066,752,232,.66)


def series(spots,pose,events,done=()):
    tracker = Tracker(spots)
    results = []
    for i,data in enumerate(events):
        event = tracker.feed(data,pose,False,10+i*.28,set(done))
        if event:
            results.append(event[0])
    return results


def rewards(spots):
    one,two,three = [frame(loot=[row]) for row in LOOT]
    for dx in (-1,0,1):
        p = replace(POSE,x=POSE.x+dx)
        assert series(spots,p,[START,one,frame(),two,three])==[BOX]
        assert not series(spots,p,[one,two,three])
        assert not series(spots,p,[frame(loot=LOOT),START,frame(loot=LOOT)])
        assert not series(spots,p,[START,one,frame(loot=['盎司×15000']),three])
        assert not series(spots,p,[START,one,one,one])
        assert not series(spots,p,[START,one,frame(loot=['反应釜晶体×5']),two,three])
        assert not series(spots,p,[START,one,frame(banner='开箱失败'),two,three])
        assert series(spots,p,[START,one]+[frame()]*5+[two])==[BOX]
        assert not series(spots,p,[START,one]+[frame()]*8+[two])
    for p in (PAIR,replace(PAIR,x=2065)):
        assert series(spots,p,[START,one,two,three])==[BY_ID['FC0506']]
        assert not series(spots,p,[START,one,two,three],{BY_ID['FC0506']})
        assert not series(spots,p,[START,one,two,frame(loot=['声望'])])
    twin = {BOX:spots[BOX],42:replace(spots[BOX],x=1381)}
    t = Tracker(twin)
    for i,(f,p) in enumerate([(START,POSE),(START,replace(POSE,x=1375)),(frame(loot=LOOT),POSE)]):
        assert not t.feed(f,p,False,10+i*.3,{42})
    print('PASS moving candidates, repeated, partial, conflicting, expired and adjacent loot')


def wrong_tier(spots):
    basic = ['反应釜晶体×5','盎司×1000','声望×10']
    for key,pose,correct,wrong,tier in (
            ('BC0004',Fix(2420,315,10,.73),basic,LOOT,0),
            ('FC0406',Fix(2294,325,0,.76),LOOT,basic,1),
            ('FC0304',POSE,LOOT,basic,1)):
        for dx in (-1,0,1):
            p = replace(pose,x=pose.x+dx)
            assert series(spots,p,[START,frame(loot=correct)])==[BY_ID[key]]
            for loot in (wrong,['盎司×1','声望×1']):
                assert not series(spots,p,[START,frame(loot=loot)])
            assert not series(spots,p,[START,frame(loot=wrong[:1]),frame(loot=correct[1:])])
            for loot,visual in ((correct,1-tier),(wrong,tier),([],1-tier)):
                t = Tracker(spots)
                assert not t.feed(START,p,False,10,set())
                assert not t.feed(frame(loot=loot),p,False,10.3,set(),visual)
                assert not t.feed(frame(loot=correct),p,False,10.6,set())
    t = Tracker(spots)
    assert not t.feed(START,PAIR,False,10,set())
    assert not t.feed(frame(loot=LOOT),PAIR,False,10.3,set(),0)
    print('PASS swapped rewards, partial conflicts, wrong image tier and mixed neighbors at measured offsets')


def missed_prompt(r,g):
    n = BY_ID['FC0406']
    p = Fix(2294,325,0,.76)
    empty,paid = frame(),frame(loot=LOOT)
    before = [empty,empty]
    for dx in (-1,0,1):
        pose = replace(p,x=p.x+dx)
        assert series(r.plan.spots,pose,before+[paid,paid,paid])==[n]
        assert series(r.plan.spots,pose,before+[frame(loot=LOOT[:1]),paid,paid])==[n]
    for events in ([paid,paid], [empty,paid,paid], [paid,empty,empty,paid,paid],
                   before+[paid,empty,paid], before+[paid,frame(banner='任务完成'),paid],
                   before+[frame('输入密码'),paid,paid],before+[frame(loot=['声望×200']),paid,paid]):
        assert not series(r.plan.spots,p,events)
    for pose in (PAIR,replace(p,x=2299),replace(p,score=.61),None):
        assert not series(r.plan.spots,pose,before+[paid,paid])
    for other in ('保险箱','密码箱','基础'):
        spots = {n:r.plan.spots[n],1:replace(r.plan.spots[n],x=2304,category=other)}
        assert not series(spots,p,before+[paid,paid])
    t = Tracker(r.plan.spots)
    for i,f in enumerate(before+[paid]):
        assert not t.feed(f,p,False,10+i*.3,set())
    t.reset()
    assert not t.feed(paid,p,False,11,set())
    assert not series(r.plan.spots,p,before+[paid,paid],{n})
    if HAS_TEMPLATES:
        original = Image.open('work/reward_sample/11770_110107_0_r.png').convert('L')
        region = Image.new('L',(340,474))
        region.paste(original.resize((51,474)),(255,3))
        tier = g['strip_tier'](region)
        assert tier==1
        for label,expect in [('声望×20',[n]),('声望×200',[])]:
            t = Tracker(r.plan.spots)
            for i in range(2):
                assert not t.feed(empty,p,False,10+i*.3,set())
            hit = t.feed(frame(loot=[label]),p,False,10.6,set(),tier)
            assert ([hit[0]] if hit else [])==expect
    print('PASS FC0406 missed prompt, offsets, visual tier, empty baseline, stale loot, locks and neighbors')


def reward_only(r,g):
    from types import SimpleNamespace
    from queue import Queue
    from observations import opening_effect
    from PIL import ImageDraw
    p = Fix(2420,315,10,.54)  # BC0004 实测距离约 3.5，开动画后约 2.5。
    q = replace(p,x=2421)
    n = BY_ID['BC0004']
    empty = frame()
    loot = ['反应釜晶体 ×5','盎司 ×1000','材料 ×2','道具 ×2','声望 ×10']
    paid = frame(loot=loot)
    def run(events):
        seen = []
        t = Tracker(r.plan.spots)
        for i,(f,pose,tier,anim) in enumerate(events):
            event = t.feed(f,pose,False,10+i*.32,set(seen),tier,anim)
            if event:
                seen.append(event[0])
        return seen
    blank = (empty,p,None,False)
    hit = (empty,q,0,False)
    start = [blank,blank]
    assert run(start+[hit,hit,hit])==[n]
    assert run(start+[(empty,q,0,True)])==[n]
    assert run(start+[(empty,None,0,False),(empty,replace(q,x=2413),0,False)])==[n]
    assert run(start+[(frame('X 开启宝箱'),q,None,False),hit,hit])==[n]
    for negative in ([hit,hit], [hit]+start+[hit,hit], start+[hit,blank,hit],
                     start+[(empty,q,1,True)], start+[(empty,q,None,True)]*2,
                     start+[(frame(banner='任务完成'),q,0,True),hit,hit],
                     start+[(frame(loot=['盎司 ×15000']),q,0,True)],
                     start+[(empty,PAIR,0,False)]*3,start+[(empty,replace(q,x=2380),0,True)]):
        assert not run(negative),negative
    for k in (0,1,2):
        spot = next(s for s in r.tracker.chests.values() if s.category==('基础','精工','珍藏')[k])
        t = Tracker({321:spot})
        pose = Fix(round(spot.x),round(spot.y),0,.8)
        for i in range(4):
            event=t.feed(empty,pose,False,5+i*.3,set(),None if i<2 else k)
        assert event and event[0]==321
    assert series(r.plan.spots,replace(q,score=.73),[empty,empty,paid,paid])==[n]
    assert not series(r.plan.spots,replace(q,score=.73),[empty,empty,frame(loot=loot[:2])]*2)
    print('PASS BC0004 3.5 -> 2.5, no button, no scene, five lines, all tiers, stale and wrong tier')
    if not HAS_TEMPLATES:
        return
    from test_auto_scale import tier_image
    from observations import glow_visible
    dark = Image.new('RGB',(262,185))
    assert not glow_visible(dark)
    for code in ['BC0007','FC0406','LC1002']:
        path = Path('outputs/atlas')/(code+'.webp')
        if not path.exists():
            continue
        with Image.open(path) as im:
            crop = tuple(round(im.size[i%2]*x) for i,x in enumerate([.29,.26,.71,.74]))
            assert glow_visible(im.crop(crop).resize(dark.size)),code
    r.fix = q
    with patch.object(r.observer,'update',return_value=[n]),patch.dict(g,capture=lambda *a:None,
            chest_scene=lambda *_:Image.new('RGB',(262,185))):
        with patch.dict(g,glow_visible=lambda _:True):
            r.observe(dark,focus=42)
            assert n not in r.inferred
        r.observe(dark,focus=42)
        assert n in r.inferred and n not in r.done
        r.save([],True)
    scene = Image.new('RGB',(262,185))
    assert not opening_effect(scene)
    draw = ImageDraw.Draw(scene)
    for x in range(40,100,4):
        draw.point((x,48+x%5),(231,137,75))
    draw.line((40,64,94,65),fill=(240,242,255),width=2)
    assert opening_effect(scene)
    r.live=True
    r.fix=p
    r.save([])
    r.tracker.reset()
    r.reader=SimpleNamespace(busy=False,failed=False,results=Queue(),close=lambda:None)
    r.reader.submit=lambda parts,meta:r.reader.results.put((empty,meta))
    ui = SimpleNamespace(GetForegroundWindow=lambda:42)
    dark=Image.new('L',(42,395))
    strip=tier_image(0)
    assert g['strip_tier'](strip)==0
    with patch.dict(g,gui=ui,game=lambda:(42,3200,2000,1.66),task_regions=lambda *_:[None,None,Image.new('L',(340,474)),None],
                    capture=lambda **kw:im,chest_scene=lambda *_:None),patch('time.monotonic') as clock:
        for i,im in enumerate([dark,dark,dark,strip,strip,strip,strip]):
            clock.return_value=100+i*.31
            if i==3:r.fix=q
            r.read_tasks(42)
    assert r.done==[n] and r.history[-1][1]=='右侧新奖励复核',r.history
    assert r.diagnostics.path.read_text('utf8').count('BC0004  已记')==1
    r.manual(None)
    r.save([])
    r.live=True
    print('PASS frame capture through controller, weak fix, no visual contact, one record')


def tasks(spots):
    pay = frame(loot=['声望×200'])
    completed = frame(banner='任务完成 开箱快乐')
    grid = frame(banner='故障电网已关闭')
    assert series(spots,GRID,[grid,frame(),grid])==[BY_ID['PG1003']]
    assert series(spots,GRID,[completed,frame(),pay])==[QIDS['ER0801']]
    assert not series(spots,GRID,[pay,completed,pay])
    assert not series(spots,GRID,[completed,frame(banner='任务更新'),pay])
    assert not series(spots,GRID,[completed,frame(loot=['反应釜晶体×20'])])
    assert not series(spots,GRID,[grid,frame(banner='未完成'),grid])
    lock = frame('撬锁')
    first = frame(loot=['反应釜晶体×50'])
    last = frame(loot=['盎司×1500','声望×30'])
    assert series(spots,SAFE,[lock,first,last])==[BY_ID['SF1001']]
    assert not series(spots,SAFE,[lock,first,frame(banner='开锁失败'),last])
    assert not series(spots,SAFE,[first,lock,first,last])
    assert series(spots,SAFE,[lock,frame('橇锁成功')])==[BY_ID['SF1001']]
    assert series(spots,CODE,[frame('输入密码'),frame('密码输入正确')])==[BY_ID['SF0102']]
    assert not series(spots,CODE,[frame('输入密码'),frame('密码错误'),frame('密码输入正确')])
    print('PASS safe, password, delayed task reward, stale reward, grid gap and negative banner')


def images(r,g):
    folder = Path('work/reward_sample')
    mini = Image.open(folder/'11541_110107_1.png')
    button = Image.open(folder/'11541_110107_1_p.png')
    reward = Image.open(folder/'11770_110107_0_r.png')
    missing = Image.new('L',button.size)
    blank = Image.new('L',reward.size)
    obs = Observer(r.city,r.points)
    with patch('time.monotonic') as clock:
        clock.return_value=20.
        obs.arm(102025,20.,(102000,102025,104010))
        with patch('observations.reward_tier',return_value=None):
            assert obs.read_reward(reward,False) is None
        assert obs.awaiting_reward()
        clock.return_value=20.25
        assert obs.read_reward(reward,False)==102025
        assert not obs.read_reward(reward,False)
        # 图形还在，数字尚未出现。不得直接把这份奖励分给唯一的箱子。
        from PIL import ImageDraw
        unclear = reward.convert('L')
        for y in (95,130,235):
            ImageDraw.Draw(unclear).rectangle((22,y,39,y+12),fill=40)
        from observations import reward_match, reward_tier
        match = reward_match(unclear)
        assert match and reward_tier(match) is None
        clock.return_value=22.
        obs.arm(BOX,22.)
        assert obs.read_reward(unclear,False) is None and obs.awaiting_reward()
        clock.return_value=22.3
        assert obs.read_reward(reward,False)==BOX
        assert not obs.read_reward(reward,False)
        r.fix = POSE
        r.last_frame = mini.tobytes()
        with patch.object(r,'read_tasks'),patch.dict(g,capture=lambda *a,**kw:loot if kw else tip):
            for ts,tip,loot in [(30,missing,blank),(30.1,button,blank),(30.2,button,blank),
                                (31.1,missing,blank),(31.2,missing,reward)]:
                clock.return_value = ts
                r.process_frame(mini,42)
                assert not r.inferred
                assert r.done==([BOX] if ts==31.2 else [])
        r.restore(BOX)
        assert not r.done
        assert not r.observer.pending
    print('PASS unclear first reward, later clear image, late prompt on stationary HUD, no inference from prompt loss')


def historical(r):
    spot = r.plan.spots[BOX]
    frame = Image.new('RGB',(192,192))
    obs = Observer(r.city,[row for row in r.points if row[0]==BOX])
    p = Fix(spot.x+15,spot.y,0,.79)
    def check(dx,score=.79,state='clear'):
        with patch.object(obs,'classify',return_value=state):
            return obs.update(frame,replace(p,x=p.x+dx,score=score),set(),hidden)
    hidden=[]
    with patch('time.monotonic') as clock:
        for i in range(26):
            clock.return_value=50+i*.15
            assert not check(i%5)
        for i in range(12):
            clock.return_value=60+i*.15
            assert not check(0,.56)
        for i in range(9):
            clock.return_value=70+i*.15
            assert not check(0,state='unknown' if i==5 else 'clear')
        for i in range(10):
            clock.return_value=80+i*.15
            hidden = check(0)
        assert hidden==[BOX]
        with patch.object(obs,'classify',return_value='box'):
            assert not obs.update(frame,p,set(),hidden)
    print('PASS no inference while passing, weak, obscured or short; stable ground and reappearing icon')


def logs(r):
    path = r.diagnostics.path
    t = time.monotonic()
    for i,entry in enumerate([START,frame(loot=LOOT[:1]),frame(loot=LOOT[1:2]),frame(loot=LOOT)]):
        entry[0]=['聊天测试文本ABC']
        r.apply_text(entry,POSE,False,t+i*.2)
    assert r.done==[BOX] and len(r.history)==1
    r.restore(BOX)
    r.apply_text(frame(loot=LOOT),POSE,False,t+1)
    assert not r.done
    r.apply_text(START,PAIR,False,t+2)
    r.apply_text(frame(loot=LOOT[:2]),PAIR,False,t+2.2)
    r.apply_text(frame(),PAIR,False,t+9)
    text=path.read_text('utf8')
    assert all(word in text for word in ['FC0304','FC0506','已记','撤销','缺少完整数值','超时'])
    assert all(word not in text for word in ['聊天测试文本ABC','2000','反应釜晶体','1376,532','0322'])
    rotated = RecognitionLog(path.with_name('rotate.log'))
    rotated.LIMIT=120
    for i in range(20):
        rotated('模拟事件',i)
    assert rotated.path.stat().st_size<=120 and rotated.path.with_suffix('.log.1').exists()
    RecognitionLog(path/'unwritable')('只读目录')
    print('PASS local diagnostics, failed attempt, no OCR text, recovery, size cap and unavailable log')


if __name__=='__main__':
    r,g,tmp=create()
    try:
        r.live=True
        rewards(r.plan.spots)
        wrong_tier(r.plan.spots)
        missed_prompt(r,g)
        reward_only(r,g)
        tasks(r.plan.spots)
        if HAS_TEMPLATES:
            images(r,g)
            historical(r)
        logs(r)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
