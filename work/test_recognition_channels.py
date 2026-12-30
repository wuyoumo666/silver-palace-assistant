"""只用已有点位、局部回放和内存构造的提示，进度写入独立临时目录。"""
import json
from dataclasses import replace
from queue import Queue
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image
from preview_ui import create
from atlas_data import BY_ID
from explore import Planner
from locator import BASE, Fix
from observations import Observer
from task_tracker import Tracker, package_reward, safe_reward
from test_chest_ocr import BOX, LOOT, POSE, frame
from test_recognition import START, SAFE, CODE, GRID
from test_street import P, M, LP, MB, FIRST, SECOND

EMPTY = frame()
PAID = frame(loot=LOOT)
BASIC = [FIRST[0],FIRST[1],FIRST[-1]]
PRECIOUS = ['反应釜晶体×20','盎司×4000','声望×40']
LC = Fix(1391,1723,0,.76)


def play(spots,pose,events,logs=None):
    report = (lambda reason,*ids: logs.append(reason)) if logs is not None else None
    tracker = Tracker(spots,report)
    got = []
    for at,data,*args in events:
        pos = args[0] if args else pose
        tier = args[1] if len(args)>1 else None
        hit = tracker.feed(data,pos,False,at,set(got),tier)
        if hit:
            got.append(hit[0])
    return got


def timers(spots):
    t = Tracker(spots)
    assert t.collect({},0.) and t.first_part is None
    assert t.collect({'晶体':10},2.) and t.collect({'晶体':10},3.8)
    assert not t.collect({'盎司':2000,'晶体':20},4.) and t.parts=={'晶体':10}
    assert not t.collect({'盎司':2000},4.3)
    one = frame(loot=LOOT[:1])
    rest = frame(loot=LOOT[1:])
    first = [(1,START),(3,START),(7,EMPTY)]
    assert play(spots,POSE,first+[(10,PAID)])==[BOX]
    assert not play(spots,POSE,first+[(10.1,PAID)])
    assert play(spots,POSE,first+[(9.9,one),(11.95,rest)])==[BOX]
    assert not play(spots,POSE,first+[(9.9,one),(10.7,one),(11.8,one),(12.2,rest)])
    assert not play(spots,POSE,[(1,START),(2,one),(3,frame('开启宝箱',loot=LOOT[:1])),(4.3,rest)])
    assert not play(spots,POSE,[(1,START),(2,one),(3.8,frame(loot=['反应釜晶体×5'])),(4,rest)])
    assert not play(spots,POSE,[(1,START),(2,one),(3.8,rest,POSE,0)])
    outer = replace(POSE,x=1381)
    assert play(spots,outer,[(1,START),(3,PAID)])==[BOX]
    assert not play(spots,outer,[(1,EMPTY),(1.4,EMPTY),(2,PAID),(2.4,PAID)])
    assert not play(spots,replace(outer,x=1382),[(1,START),(3,PAID)])
    twin = {BOX:spots[BOX],42:replace(spots[BOX],x=1387)}
    assert not play(twin,outer,[(1,START),(3,PAID)])
    overlap = frame('开启宝箱',loot=LOOT)
    assert not play(spots,POSE,[(1,EMPTY),(1.3,EMPTY),(1.5,overlap),(1.8,overlap),(2,PAID)])
    extra = frame(loot=['书签×2'])
    assert not play(spots,POSE,[(1,extra),(1.3,extra),(1.5,PAID),(1.8,PAID)])
    assert not play(spots,POSE,[(1,frame('开启宝箱',loot=extra[2])),(1.5,PAID)])
    assert not play(spots,POSE,[(1,START),(2,frame(loot=['声望2/0','盎司×2000']))])
    assert not play(spots,POSE,[(1,START),(2,frame(loot=['声望×20','盎司2／000']))])
    logs = []
    assert play(spots,POSE,[(1,START),(2,PAID)],logs)==[BOX]
    assert not any('未记' in row for row in logs),logs
    print('PASS last prompt, independent first row deadline, repeated rows, tier and 8px boundary')


def precious(spots):
    n = BY_ID['LC1002']
    a,b,c = [frame(loot=[v]) for v in PRECIOUS]
    base = [(10,EMPTY),(10.2,EMPTY),(10.5,a),(11.4,b),(12.2,c)]
    for dx in (-1,0,1):
        p = replace(LC,x=LC.x+dx)
        assert not play(spots,p,base)
        for event in ((12.5,b),(12.5,EMPTY,p,2)):
            assert play(spots,p,base+[event])==[n]
        for event in ((12.5,frame(loot=['盎司'])),(12.5,frame(loot=['声望×20'])),
                      (12.5,EMPTY,p,0),(12.8,c),(12.5,frame(banner='任务完成',loot=PRECIOUS))):
            assert not play(spots,p,base+[event])
        assert not play(spots,p,base[:-1]+[(12.2,EMPTY,p,2),(12.4,b)])
        for category in ('珍藏','基础','保险箱'):
            twin = {n:spots[n],42:replace(spots[n],x=1394,category=category)}
            assert not play(twin,p,base+[(12.5,a)])
    print('PASS LC1002 cumulative exact values and one new digit or image, no neighbor, conflict or stale evidence')


def image_timing():
    image = Image.new('L',(42,395))
    report = Mock()
    obs = Observer(image,[[BOX,0,0,1]],report)
    with patch('time.monotonic') as clock,patch('observations.reward_match',return_value=True), \
            patch('observations.reward_tier') as tier:
        for delay,expected in ((1.9,BOX),(2.3,None)):
            clock.return_value = 10
            obs.arm(BOX,10)
            clock.return_value = 12
            obs.arm(BOX,12)
            clock.return_value = 18.9
            tier.return_value = None
            assert obs.awaiting_reward() and not obs.read_reward(image,False)
            clock.return_value += 1.5
            assert not obs.read_reward(image,False)
            tier.return_value = 1
            clock.return_value = 18.9+delay
            assert obs.read_reward(image,False)==expected
            assert not obs.awaiting_reward()
        clock.return_value = 30
        obs.arm(BOX,30)
        assert not obs.read_reward(image,True)
        assert not obs.read_reward(image,False)
    print('PASS first late image gets bounded retry time, stale pre-existing image stays blocked')


def street(spots):
    for row in ('迷失包裹1','获得 迷 失 包 裏 × 1 ！','迷失包裹＊１','杂迷失包裹x1货','迷失包裹✕1',
                '迷失包里×1','迷 失 包 裹 × ！ 1','迷失包裹×\x60 1'):
        paid = frame(loot=[row])
        assert package_reward([row])
        for p in (P,replace(P,score=.55),replace(P,x=P.x-6)):
            assert play(spots,p,[(1,EMPTY),(1.5,paid),(2,paid)])==[LP]
        assert not play(spots,P,[(1,paid),(1.3,EMPTY),(2,paid)])
        assert not play(spots,P,[(1,EMPTY),(1.3,frame(banner=row))])
    for suffix in ('10','1 / 3','×１／Ｎ','1.0','1,000','x1%','x0','x1℃','×1@','x1《1','1O',''):
        assert not package_reward(['已获得迷失包裹'+suffix])
    for prefix in ('交付','寻找','收集','任务','未获得','提交'):
        assert not package_reward([prefix+'迷失包裹×1'])
    path = [(1+i*.22,EMPTY,replace(P,x=P.x+3*i)) for i in range(6)]
    final = [(2.32,frame(loot=['获得迷失包裹1']),replace(P,x=P.x+18))]
    assert play(spots,P,path+final)==[LP]
    assert not play(spots,P,path[:4]+[(1.88,EMPTY,None)]+path[5:]+final)
    pickup = frame(loot=['迷失包裹 ×1'])
    for miss in (None,replace(P,score=.42)):
        assert play(spots,P,[(1,EMPTY),(1.25,EMPTY,miss),(1.6,pickup)])==[LP]
        assert not play(spots,P,[(1,EMPTY),(1.25,pickup,miss),(1.6,pickup)])
        assert play(spots,P,[(1,EMPTY),(1.25,EMPTY,miss),(1.9,pickup)])==[LP]
        covered = [(1,EMPTY),(1.25,EMPTY,miss),(1.4,EMPTY,miss)]
        assert play(spots,P,covered+[(1.6,pickup)])==[LP]
        assert play(spots,P,covered+[(1.7,EMPTY,miss),(2.19,pickup)])==[LP]
        assert not play(spots,P,covered+[(1.55,EMPTY,miss),(1.75,EMPTY,miss),(1.9,pickup)])
        assert not play(spots,P,covered+[(2.21,pickup)])
        assert not play(spots,P,covered+[(1.6,pickup,miss),(1.8,pickup)])
    for miss in (None,replace(M,score=.33),replace(M,x=M.x-5)):
        start = [(1,EMPTY),(1.25,EMPTY),(1.5,EMPTY,miss)]
        paid = [(1.8,frame(loot=BASIC[:1])),(2.1,frame(loot=BASIC[1:]))]
        assert play(spots,M,start+paid)==[MB]
        assert not play(spots,M,start+[(1.7,EMPTY,miss)]+paid)
    start = [(1,EMPTY),(1.3,EMPTY),(1.7,frame(loot=BASIC[:2]))]
    for noise in ([],['无关杂字']):
        assert play(spots,M,start+[(2,frame(loot=noise)),(2.3,frame(loot=BASIC[-1:]))])==[MB]
    assert play(spots,M,start+[(4.5,frame(loot=BASIC[-1:]))])==[MB]
    assert not play(spots,M,start+[(3,frame(loot=BASIC[:2])),(4.8,frame(loot=BASIC[-1:]))])
    for noise in (frame(loot=['声望×20']),frame('撬锁'),frame(banner='任务失败')):
        assert not play(spots,M,start+[(2,noise),(2.3,frame(loot=FIRST)),(2.6,frame(loot=SECOND))])
    stale = frame(loot=['书签×2'])
    assert not play(spots,M,[(1,stale),(1.3,stale),(1.6,frame(loot=BASIC)),(2,frame(loot=BASIC))])
    assert play(spots,M,[(1,EMPTY),(1.3,EMPTY),(1.6,stale),
                         (2,frame(loot=BASIC[:1])),(2.5,frame(loot=BASIC[1:]))])==[MB]
    print('PASS LP0707 inline variants, fractions, run with intervening empty results, MB0702 grace, stale and conflicts')


def parcel_entry(spots):
    paid = frame(loot=['迷失包裹×1'])
    for code,pos in (('LP0707',P),('LP1003',Fix(1386,1557,0,.79)),('LP0416',Fix(1713,478,0,.73))):
        # 前两处是实测拾取偏移，LP0416 按地图点位模拟进圈。两次读字之间有一帧定位。
        n = BY_ID[code]
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
            start = replace(pos,x=pos.x+11*dx,y=pos.y+11*dy)
            mid = replace(pos,x=pos.x+5*dx,y=pos.y+5*dy)
            t = Tracker(spots)
            assert t.near_street(start,False) is None
            assert not t.feed(EMPTY,start,False,10,set())
            assert t.package_entry and t.package_entry.num==n and not t.street_watch
            t.record_position(mid,10.12)
            assert t.feed(paid,pos,False,10.25,set())[0]==n
            assert not t.feed(paid,pos,False,10.5,set())
    start,mid = replace(P,x=P.x-11),replace(P,x=P.x-5)
    for case in ('jump','weak','empty','stale','no_fix','neighbor','old','other','reset','layer','outside','late','done'):
        data = {LP:spots[LP],42:replace(spots[LP],x=start.x-6)} if case=='neighbor' else spots
        t = Tracker(data)
        first = paid if case=='old' else frame(loot=['其他物品×2']) if case=='other' else EMPTY
        assert not t.feed(first,start,False,10,set())
        if case=='reset':
            t.reset()
        if case=='no_fix':
            t.record_position(None,10.06)
        if case!='jump':
            t.record_position(replace(mid,score=.42) if case=='weak' else mid,10.24 if case=='late' else 10.12)
        hit = t.feed(EMPTY if case=='empty' else paid,start if case=='outside' else P,case=='layer',
                     11 if case=='stale' else 10.25,{LP} if case=='done' else set())
        assert not hit,case
    for rows in (['迷失包裹×10'],['迷失包裹×1','0'],['任务','迷失包裹×1'],['迷失包裹×1/3']):
        start = [(1,EMPTY),(1.2,frame(loot=rows)),(1.4,paid)]
        assert not play(spots,P,start)
        assert play(spots,P,start+[(6,EMPTY),(6.2,paid)])==[LP]
    # LP0607 与 LP0608 中间经过交叠区，即便第二次读字已回到起点也不能归属。
    origin = Fix(1978,1149,0,.76)
    for y in (1148,1154,1158,1163,1180):
        t = Tracker(spots)
        assert not t.feed(EMPTY,origin,False,10,set())
        t.record_position(replace(origin,y=y),10.1)
        hit = t.feed(paid,origin,False,10.3,set())
        assert (hit[0] if hit else None)==(BY_ID['LP0607'] if y==1148 else None)
    # LP0416 模拟动画延迟。连续小地图定位才能承接超过 2.5 秒的新奖励。
    p = Fix(1713,478,0,.73)
    for case in ('still','run','gap','expired','no_path'):
        t = Tracker(spots)
        assert not t.feed(EMPTY,p,False,10,set())
        q = p
        for step in range(1,16):
            q = replace(p,x=p.x+step) if case=='run' else p
            if case!='no_path':
                t.record_position(None if step==7 and case=='gap' else q,10+.2*step)
        hit = t.feed(paid,q,False,13.3 if case=='expired' else 13.1,set())
        assert (hit[0] if hit else None)==(BY_ID['LP0416'] if case in ('still','run') else None),case
    print('PASS parcel entry, earlier unique fix, stale, clipped quantity, task fade, reset and neighbor')


def log_times(spots):
    # 复现日志的秒级时间间隔，帧内的时刻、遮挡与站位偏移为模拟。
    bc,mb = BY_ID['BC0608'],BY_ID['MB0406']
    money = [(43,frame(loot=BASIC[:1])),(43.3,frame(loot=BASIC[1:]))]
    for dx in (-1,0,1):
        x,y = spots[bc].x,spots[bc].y
        p = Fix(round(x)+dx,round(y)-1,0,.72)
        assert play(spots,p,[(36,START),(41.9,EMPTY)]+money)==[bc]
        x,y = spots[mb].x,spots[mb].y
        p = Fix(round(x)+dx,round(y)-1,0,.72)
        before = [(34+i*.2,EMPTY) for i in range(24)]
        after = [(39,frame(loot=BASIC[:1])),(39.6,frame(loot=BASIC[1:]))]
        assert play(spots,p,before+[(38.8,EMPTY,None)]+after)==[mb]
        assert not play(spots,p,before+[(38.8,EMPTY,replace(p,x=p.x+14))]+after)
    print('PASS BC0608 and MB0406 log timing with simulated near offsets and one missing fix')


def overlap(spots):
    payment = frame(loot=BASIC+['书签×2','书×2'])
    events = [(1,EMPTY),(1.3,EMPTY),(1.6,payment),(1.9,payment)]
    # MB0006/BC0015 和 MB0405/BC0414 两组点位中心均略超 12 像素。
    for key,x,y in (('MB0006',2501,788),('MB0405',1795,462)):
        n = BY_ID[key]
        p = Fix(x,y,0,.78)
        s = spots[n]
        home = replace(p,x=round(s.x),y=round(s.y))
        assert play(spots,home,events)==[n]
        assert not play(spots,p,events)
        assert not play(spots,home,events[:2]+[(1.45,EMPTY,p)]+events[2:])
    edge = Fix(1979,488,0,.72)
    assert play(spots,edge,events)==[BY_ID['MB0406']]
    assert not play(spots,replace(edge,score=.5),events)
    assert not play(spots,replace(edge,x=1980),events)
    # 两只精工箱相距 15 像素，路过正中间再返回也必须取消。
    p = Fix(1287,1572,0,.8)
    assert not play(spots,p,[(1,START),(1.3,EMPTY,replace(p,y=1579)),(1.6,PAID)])
    print('PASS overlapping sources beyond 12px, strong isolated mailbox offset, extra chest between scans')


def locks(spots):
    safe = BY_ID['SF1001']
    code = BY_ID['SF0102']
    outer = replace(SAFE,x=1181)
    lock = frame('F 橇锁')
    ok = frame(banner='撬锁成功')
    assert play(spots,outer,[(1,lock),(89,ok,None)])==[safe]
    assert not play(spots,replace(outer,x=1182),[(1,lock),(2,ok)])
    assert not play(spots,SAFE,[(1,lock),(61,lock),(91.1,ok)])
    assert not play(spots,SAFE,[(1,lock),(2,frame(banner='开锁失败')),(3,ok)])
    assert not play(spots,SAFE,[(1,lock),(2,ok,CODE)])
    assert not play(spots,SAFE,[(1,lock),(2,frame(banner='任务完成',loot=LOOT)),(3,ok)])
    assert play(spots,CODE,[(1,frame('密码锁箱')),(65,frame(banner='密码正确'),None)])==[code]
    for k in ('SF0605','SF0606'):
        n = BY_ID[k]
        s = spots[n]
        p = Fix(round(s.x)+1,round(s.y)-1,0,.72)
        assert play(spots,p,[(1,lock),(10,EMPTY,None),(60,PAID)])==[n]
        assert not play(spots,p,[(1,EMPTY),(10,EMPTY,None),(60,PAID)])
    print('PASS measured safe and password positions, fixed TTL, cancel, other location and SF0605/SF0606')


def direct_safe(spots):
    key = BY_ID['SF0207']
    s = spots[key]
    first = frame(loot=LOOT[:1])
    second = frame(loot=LOOT[:2])
    # 只沿用实测时段、距离分档和命中项数。偏移方向及具体是哪两行均为模拟。
    series = [(i*.25,START if i<=26 else second if i==48 else first if 34<=i<=51 else EMPTY)
              for i in range(1,68)]
    for x,y in ((4,1),(-4,-2),(0,4)):
        p = Fix(round(s.x)+x,round(s.y)+y,0,.74)
        assert play(spots,p,series)==[key]
        assert not play(spots,p,series[26:])
        assert not play(spots,p,series[:47]+series[49:])
        assert not play(spots,p,series[:47]+[(12,frame(loot=['盎司×4000']))]+series[48:])
    prompt = [(1,START),(1.3,START)]
    paid = [(2,first),(2.4,second)]
    assert play(spots,p,prompt+paid)==[key]
    for weak in (None,replace(p,score=.4)):
        assert play(spots,p,prompt+[(2,first),(2.2,EMPTY,weak),(2.4,second)])==[key]
        assert not play(spots,p,prompt+[(2,first),(2.2,second,weak)])
        assert not play(spots,p,prompt+[(2,first),(2.2,frame(loot=['盎司×4000']),weak),(2.4,second)])
        assert not play(spots,p,prompt+[(2,first,weak),(6.1,first),(6.6,second)])
        assert not play(spots,p,prompt+[(6,START,weak),(8.4,first),(8.6,second)])
    assert not play(spots,p,prompt[:1]+paid)
    assert not play(spots,p,prompt+[(2,PAID)])
    assert not play(spots,p,[(.3,first)]+prompt+paid)
    assert not play(spots,p,prompt+[(2,first),(6.6,second)])
    assert not play(spots,p,prompt+[(7,first),(8.4,second)])
    assert not play(spots,p,prompt+[(2,first),(2.2,second,SAFE)])
    assert not play(spots,p,prompt+[(2,first),(2.2,second,p,1)])
    assert not play(spots,CODE,prompt+paid)
    assert not play(spots,p,[(1,frame('撬锁',loot=['其他物品×2'])),(2,PAID)])
    assert safe_reward(LOOT,key) and safe_reward(['x10','×2,000','×20'],key)
    assert not safe_reward(['物品x10','纸条x20','报酬x2000'],key)
    assert not safe_reward(['声望2/0','盎司×2000','反应釜晶体×10'],key)
    assert not safe_reward(['声望×10','盎司×2000','反应釜晶体×20'],key)
    for banner in ('任务完成','挑战失败','已取消'):
        assert not play(spots,p,prompt+[(1.8,frame(banner=banner))]+paid)
    for category in ('保险箱','密码箱','精工','邮筒','解谜'):
        pair = {key:s,42:replace(s,x=s.x+10,category=category)}
        assert not play(pair,p,prompt+paid)
        if category=='精工':
            between = replace(p,x=round(s.x)+7,y=round(s.y))
            assert not play(pair,between,prompt+[(2,PAID),(2.2,PAID)])
    for n in ('SF0605','SF1106','SF0702'):
        q = spots[BY_ID[n]]
        pos = Fix(round(q.x),round(q.y),0,.76)
        assert not play(spots,pos,prompt+paid)
    print('PASS SF0207 timing, repeated single row, stale, late, mixed, neighbors, banner and location change')


def sync_timing(r):
    p = Fix(1287,1572,0,.8)
    q = replace(p,y=1586)
    box = BY_ID['FC1004']
    # 图像识别已经看到更新的一帧，文字识别才把旧结果送回主线程。
    with patch('time.monotonic',return_value=20.55):
        for crossed in (True,False):
            for at in (20.3,20.5):
                r.reset_scan()
                t = r.tracker
                assert not t.feed(START,p,False,20,set())
                t.record_position(q if crossed else p,20.2)
                t.record_position(p,20.4)
                r.observer.arm(box,20.4)
                r.sync_candidates()
                if crossed:
                    assert not t.chest and not r.observer.pending
                event = t.feed(PAID,p,False,at,set())
                assert (event[0] if event else None)==(box if not crossed and at>20.4 else None)
    r.reset_scan()
    print('PASS separate image and OCR timestamps, no old reward or erased path after pass-by')


def cadence(r,g):
    r.reader = SimpleNamespace(busy=False,failed=False,results=Queue(),close=Mock(),submit=Mock())
    with patch.dict(g,task_regions=Mock(return_value=None)),patch('time.monotonic',return_value=10.) as clock:
        for code in ('SF0207','SF0605','SF0606','BC0608','FC1004','LC1002'):
            s = r.plan.spots[BY_ID[code]]
            r.fix = Fix(round(s.x)+1,round(s.y)-1,0,.76)
            r.next_scan = clock.return_value+.25
            g['task_regions'].reset_mock()
            r.read_tasks(42)
            g['task_regions'].assert_called_once()
            assert g['task_regions'].call_args.args[-1] is True
            assert abs(r.next_scan-clock.return_value-.16)<1e-6
            clock.return_value += .05
        # 用户可以关掉宝箱。包裹仍应靠单独的定位轨迹承接第一帧拾取。
        with patch.object(r.pad,'chests',False),patch.object(r,'record_event') as record:
            r.reset_scan()
            r.fix = replace(P,x=P.x-11)
            r.next_scan = clock.return_value+.25
            g['task_regions'].reset_mock()
            r.read_tasks(42)
            g['task_regions'].assert_called_once()
            assert r.fast_target==LP and len(g['task_regions'].call_args.args)==1
            assert abs(r.next_scan-clock.return_value-.16)<1e-6
            r.apply_text(EMPTY,r.fix,False,clock.return_value)
            clock.return_value += .12
            r.fix = replace(P,x=P.x-5)
            r.track_chests(Image.new('L',(2,2)),42)
            clock.return_value += .12
            r.fix = P
            r.apply_text(frame(loot=['迷失包裹×1']),P,False,clock.return_value)
            record.assert_called_once_with(LP,'迷失包裹拾取奖励')
            r.reset_scan()
    r.stop_reader()
    print('PASS entering a chest or lock range interrupts idle delay, scans the prompt immediately')


def interruption(r,g):
    r.live = True
    reader = SimpleNamespace(busy=True,failed=False,results=Queue(),close=Mock(),clear_cache=Mock())
    r.reader = reader
    gui = SimpleNamespace(GetForegroundWindow=lambda:foreground,GetClassName=lambda _:'UnrealWindow',
                          GetWindowText=lambda _:'SilverPalace',IsIconic=lambda _:False)
    with patch.dict(g,gui=gui,capture=Mock()),patch('time.monotonic') as clock, \
            patch.object(r.play,'focus'),patch.object(r.play,'update_area'),patch.object(r,'render'):
        for kind in ('none','error','expired','switch','other','floor','timeout','cancel'):
            r.reset_scan()
            clock.return_value = 10
            foreground = 42
            r.under = False
            r.fix = SAFE
            r.read_tasks(42)
            r.apply_text(frame('撬锁'),SAFE,False,10)
            key = BY_ID['SF1001']
            assert r.tracker.lock==(key,10)
            old = r.scan_session
            clock.return_value = 101 if kind=='timeout' else 50
            foreground = 0 if kind=='switch' else 99 if kind=='other' else 42
            r.under = kind=='floor'
            if kind=='expired':
                result = SimpleNamespace(context=(old,42,False),at=48,error=None)
                with patch.object(r,'worker',Mock(take=Mock(return_value=result))):
                    assert not r.poll_location(42,None)
            elif kind=='cancel':
                r.reset_scan(keep_recent=True)
            else:
                g['capture'].return_value = None
                g['capture'].side_effect = OSError('模拟失败') if kind=='error' else None
                r.tick()
                r.root.after_cancel(r.tick_job)
                r.tick_job = None
            keep = kind in ('none','error','expired')
            assert bool(r.tracker.lock)==keep,kind
            assert r.scan_session!=old and not r.tracker.chest
            if keep:
                reader.results.put((frame(banner='撬锁失败'),(49.8,42,old,SAFE,False,None,False)))
                r.read_tasks(42)
                assert r.tracker.lock==(key,10) and not r.done
                r.apply_text(frame(banner='撬锁成功'),None,False,51)
                assert r.done==[key] and len(r.history)==1
                r.save([])
    r.stop_reader()
    print('PASS real tick and session reset with no map, failed capture, stale position, focus, floor and old OCR')


def diagnosis(spots):
    logs = []
    token = '绝不落日志ABC91027'
    for text,pos in (('任务完成'+token,None),('故障电网已关闭',None),
                     ('故障电网已关闭',replace(GRID,score=.1)),('故障电网已关闭',POSE),
                     ('任务已完成 1/2',GRID),('任务完成开箱快乐饮食之间',GRID)):
        play(spots,pos,[(1,frame(banner=text))],logs)
    play(spots,SAFE,[(1,EMPTY),(2,frame(token))],logs)
    play(spots,M,[(1,frame(loot=BASIC))],logs)
    play(spots,P,[(1,EMPTY),(1.3,frame(loot=[token]))],logs)
    for data in (frame(loot=['盎司x2000','盎司x1000']),frame(loot=['盎司x1000'])):
        play(spots,POSE,[(1,START),(1.4,frame(loot=['盎司x2000'])),(1.7,data)],logs)
    text = '\n'.join(logs)
    for reason in ('未匹配名称','缺少定位','定位偏弱','超出点位范围','进度分数','多个名称','交互栏未读出',
                   '交互字样未匹配','空奖励栏不足','奖励栏为空','未读出拾取字样','同帧奖励数值冲突','跨帧奖励数值冲突'):
        assert reason in text,(reason,text)
    assert all(s not in text for s in ('ABC','91027','盎司','2000','故障电网','开箱快乐'))
    print('PASS distinct fixed reasons without raw text, numbers, task titles or locations')


if __name__=='__main__':
    points = json.loads((BASE/'chests.json').read_text('utf8'))['points']
    spots = Planner(points).spots
    timers(spots)
    precious(spots)
    image_timing()
    street(spots)
    parcel_entry(spots)
    log_times(spots)
    overlap(spots)
    locks(spots)
    direct_safe(spots)
    diagnosis(spots)
    r,g,tmp = create()
    try:
        sync_timing(r)
        cadence(r,g)
        interruption(r,g)
    finally:
        r.root.destroy()
        tmp.cleanup()
