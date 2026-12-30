"""按现场的相对偏移、时间差和读数模拟全图。只用内存中的临时记录。"""
import json
import math
import sys
from collections import Counter
from dataclasses import replace

sys.path.insert(0,'outputs')
from atlas_data import BY_ID, INFO
from explore import Planner, Spot
from locator import BASE, Fix
from task_tracker import BASIC, CHEST_LOOT, PRECIOUS, STANDARD, Tracker, chest_loot

Rows = list[list[str]]
Step = tuple[float,Fix | None,Rows]
DIRECTIONS = ((1,0),(-1,0),(0,1),(0,-1))
EMPTY = [[],[],[],[]]
PARCEL = [[],[],['迷失包裹×1'],[]]
OPEN = [[],[],[],['开启宝箱']]
GAP = [(0,None,EMPTY),(.5,None,EMPTY),(1.,None,EMPTY)]


def paid(amounts: dict[str,int]) -> Rows:
    rows = [('反应釜' if k=='晶体' else '')+k+'×'+str(v) for k,v in amounts.items()]
    return [[],[],rows[:2]+['万物研究×2','纸质书签×2',rows[-1]],[]]


def pose(s: Spot,dx: int,dy: int,score: float=.7) -> Fix:
    return Fix(round(s.x)+dx,round(s.y)+dy,0,score)


def check(t: Tracker,steps: list[Step],expected: int | None=None,*,under: bool=False,done=(),
          tier: int | None=None,tier_at: float=0.) -> None:
    t.reset()
    hits = []
    for at,p,rows in steps:
        event = t.feed(rows,p,under,10+at,set(done).union(hits),tier if at>=tier_at else None)
        if event:
            assert p and event[0]==expected,(at,p,expected,event)
            hits.append(event[0])
    assert hits==([] if expected is None else [expected]),(INFO.get(expected,{}).get('id'),hits,steps)


def parcels(t: Tracker) -> None:
    count = 0
    for n,s in t.street.items():
        if s.category!='包裹':
            continue
        start = [(0,pose(s,-3,3,.66),EMPTY),(.25,pose(s,-1,1,.69),EMPTY)]
        covered = [(.45,None,EMPTY),(.65,None,[[],[],['迷失包裹机x1'],[]])]
        p = pose(s,1,-1,.64)
        for gap in (covered,covered+[(.94,None,EMPTY)]):
            check(t,start+gap+[(gap[-1][0]+.3,p,PARCEL)],n,under=s.underground)
        check(t,start+covered+[(.81,None,EMPTY),(.96,None,EMPTY),(1.1,p,PARCEL)],under=s.underground)
        check(t,start+covered+[(1.48,p,PARCEL)],under=s.underground)
        check(t,start+covered+[(.9,p,EMPTY)],under=s.underground)
        check(t,start+covered+[(.9,p,PARCEL)],under=s.underground,done=(n,))
        count += 1
    assert count==148
    print('PASS parcels',count,'sites, two/three missing fixes, long gaps, pass-by and done, wrong 0')


def nearby(t: Tracker,n: int,radius: float) -> list[Spot]:
    s = t.spots[n]
    return [p for k,p in t.reward_sources.items() if k!=n and s.underground==p.underground
            and math.hypot(p.x-s.x,p.y-s.y)<=radius]


def mailboxes(t: Tracker) -> None:
    all_sites,credited = set(),set()
    trials = passed = 0
    for n,s in t.street.items():
        if s.category!='邮筒':
            continue
        all_sites.add(n)
        for dx,dy in DIRECTIONS:
            path = [pose(s,dx*d,dy*d,score) for d,score in
                    ((7,.62),(7,.58),(7,.61),(9,.62),(10,.58),(11,.61),(13,.59))]
            conflict = nearby(t,n,12) or any(math.hypot(p.x-q.x,p.y-q.y)<=8
                         for p in nearby(t,n,24) for q in path)
            overlap = any(k!=n and not p.underground and any(math.hypot(p.x-q.x,p.y-q.y)<=10 for q in path)
                          for k,p in t.street.items())
            start = [(0,path[0],EMPTY),(.23,path[1],EMPTY),(.44,None,EMPTY),(.64,None,EMPTY),(.86,path[2],EMPTY)]
            start += [(1.1,path[3],EMPTY[:3]),(1.35,path[4],EMPTY[:3])]
            end = [(1.67,path[5],paid(BASIC)[:3]),(1.97,path[6],paid(BASIC)[:3])]
            expect = None if conflict or overlap else n
            check(t,start+end,expect)
            check(t,start+end[:1])
            check(t,start+[(1.67,path[5],paid(STANDARD))]+end[1:])
            trials += 1
            if expect is not None:
                passed += 1
                credited.add(n)
    assert len(all_sites)==64 and len(credited)==63
    print('PASS mailboxes',len(all_sites),'sites,',len(credited),'clear, directions',passed,'/',trials,
          'eligible, weak drift and follow, wrong 0')


def passwords(t: Tracker) -> None:
    sites = Counter()
    for n,s in t.codes.items():
        a,b,c = [pose(s,x,-2,.67) for x in (1,2,3)]
        gap = [(0,None,EMPTY[:3]),(.41,None,EMPTY[:3]),(.84,None,EMPTY[:3])]
        back = [(1.1,a,EMPTY)]
        correct = [(1.3,b,paid(PRECIOUS)),(1.55,c,paid(PRECIOUS))]
        expect = None if s.underground else n
        check(t,gap+back+correct,expect,under=s.underground)
        for label in ('输入密码','开锁','打开保险箱'):
            start = [(0,a,[[],[],[],[label]])]
            check(t,start+correct,expect,under=s.underground)
            for wrong in (BASIC,STANDARD):
                check(t,start+[(1.3,b,paid(wrong)),(1.55,c,paid(wrong))],under=s.underground)
        for steps in (back+correct,gap[1:]+back+correct,gap+correct,gap+back+correct[:1],
                      gap+back+[(1.2,b,[[],['密码错误'],[],[]])]+correct,
                      gap+back+[(1.2,b,paid(STANDARD))]+correct,
                      gap+back+[(1.2,b,paid(BASIC))]+correct,
                      gap+back+[(1.2,b,paid(PRECIOUS)),(1.25,b,EMPTY)]+correct[:1],
                      gap+back+[(3.4,b,paid(PRECIOUS)),(3.61,c,paid(PRECIOUS))]):
            check(t,steps,under=s.underground)
        check(t,gap+back+correct,under=s.underground,done=(n,))
        sites[s.underground] += 1
    assert sites=={False:27,True:5}
    print('PASS passwords',sum(sites.values()),'sites,',sites[False],'surface,',sites[True],
          'underground guarded, two precious reads, wrong password, tiers, overlap and timeout, wrong 0')


def walls(t: Tracker) -> None:
    passed = skipped = 0
    for n in t.names['墙壁上的游戏']:
        s = t.spots[n]
        p,q = pose(s,2,-1,.78),pose(s,-3,-9,.72)
        start = [(i*.25,p,[[title,'移动小球到指定位置'],[],[],[]])
                 for i,title in enumerate(('上的游戏','壁上的游戏','墅上的游戏','覃上的游戏'))]
        gap = [(1.,None,EMPTY),(1.35,None,EMPTY),(1.68,replace(p,score=.49),EMPTY)]
        fade = [(2.,p,[[],[],['盎司×2000'],[]]),(2.4,p,[[],[],['盎司×200'],[]]),
                (2.65,p,[[],[],['盎司×2060'],[]]),(3.,None,paid(STANDARD))]
        end = [(4.33,q,paid(STANDARD))]
        blocked = any(p.category!='解谜' for p in nearby(t,n,18))
        check(t,start+gap+fade+end,None if blocked else n,under=s.underground)
        title = [['墻擘上的游戏'],[],paid(STANDARD)[2],[]]
        check(t,start+[(1.,p,title)],None if blocked else n,under=s.underground)
        for steps in (start[:1]+end,start+gap+[(1.8,None,EMPTY)]+end,start+[(4.76,q,paid(STANDARD))],
                      start+gap+[(2.,p,paid(BASIC))]+end,start+gap+[(2.,p,paid(PRECIOUS))]+end,
                      start+[(1.,p,[['移动小球到指定位置'],[],paid(STANDARD)[2],[]])],
                      start+[(1.,p,[[],[],paid(STANDARD)[2][:-1],[]])]):
            check(t,steps,under=s.underground)
        passed += not blocked
        skipped += blocked
    assert (passed,skipped)==(30,8)
    print('PASS walls',passed+skipped,'sites,',passed,'clear,',skipped,'guarded, fade, title and cutoff, wrong 0')


def guarded_offsets(t: Tracker,n: int,rows: Rows) -> int:
    s = t.chests[n]
    overlaps = 0
    for dx,dy in DIRECTIONS:
        for score in (.63,.49):
            p = pose(s,dx*9,dy*9,score)
            steps = [(0,p,EMPTY[:3]),(.33,p,EMPTY[:3]),(.66,p,rows),(1.,p,rows)]
            t.reset()
            for at,fix,frame in steps:
                t.check_path(fix,10+at)
                assert not t.reward_event(fix,10+at,chest_loot(frame[2]),None,set(),frame[2],False,False)
                assert not t.watch
            # 同一位置可能在邮筒或节庆箱的原交互圈里。完整流程另验，单列这种同档歧义。
            others = [k for k,v in t.reward_sources.items() if not v.underground and s.category=='基础'
                      and (v.category=='邮筒' or v.category=='节庆箱' and score>=.60)
                      and math.hypot(v.x-p.x,v.y-p.y)<=(8 if score>=.55 else 6)
                      and not nearby(t,k,12)]
            assert len(others)<=1
            check(t,steps,others[0] if others else None)
            if others:
                print('BASELINE overlap',INFO[n]['id'],score,'inside',INFO[others[0]]['id'])
                check(t,steps,done=others)
                overlaps += 1
    return overlaps


def chests(t: Tracker) -> None:
    deep = Counter()
    guarded = passed = blocked = overlaps = 0
    for n,s in t.chests.items():
        isolated = not nearby(t,n,24)
        if isolated:
            deep[s.category] += 1
        allowed = isolated and s.category in ('基础','精工')
        assert t.isolated_chest(n)==allowed
        rows = paid(CHEST_LOOT[s.category])[:3]
        if not allowed:
            overlaps += guarded_offsets(t,n,rows)
            guarded += 1
            continue
        p = pose(s,0,-9,.63)
        start = [(0,p,EMPTY[:3]),(.33,p,EMPTY[:3])]
        check(t,start+[(.66,p,rows),(1.,p,rows)],n)
        short = [[],[],rows[2][:2]+rows[2][-1:]]
        check(t,start+[(.66,p,short),(1.,p,short)])
        check(t,start+[(.66,p,rows)])
        check(t,start+[(.66,p,rows),(1.,p,rows)],done=(n,))
        for dx,dy in DIRECTIONS:
            path = [pose(s,dx*d,dy*d,score) for d,score in
                    ((9,.48),(8,.51),(10,.55),(12,.53),(14,.49),(17,.56),(21,.59),(23,.57))]
            entering = [(i*.32,f,EMPTY[:3]) for i,f in enumerate(path[:4])]
            gap = [(1.30,None,EMPTY[:3]),(1.61,None,rows),(1.94,None,rows)]
            moving = [(2.25,path[4],short),(2.53,path[5],short),(2.86,path[6],rows),(3.18,path[7],rows)]
            crossed = any(math.hypot(p.x-q.x,p.y-q.y)<=8 for p in nearby(t,n,32) for q in path)
            check(t,entering+gap+moving,None if crossed else n)
            check(t,entering+gap+[(2.1,None,rows)]+moving)
            check(t,entering+gap)
            passed += not crossed
            blocked += crossed
    assert deep=={'基础':100,'精工':38,'珍藏':15} and guarded==155 and overlaps==4
    print('PASS isolated surface chests',dict(deep),'offset enabled',sum(deep.values())-deep['珍藏'],
          'directions',passed,'clear,',blocked,'crossed, wrong 0')
    print('PASS offset channel rejected',guarded*8,'nearby/precious trials, existing other-source overlaps',overlaps)


def between_scans(t: Tracker) -> None:
    mail = next(s for s in t.street.values() if s.category=='邮筒')
    box = next(s for n,s in t.chests.items() if s.category=='精工' and t.isolated_chest(n))
    for s,dx,crossing,loot in ((mail,6,10,BASIC),(box,9,-9,STANDARD),(box,9,18,STANDARD)):
        # 人物已经回到原处，但两次读字之间曾跳位，或进了另一处奖励圈。
        other = replace(s,x=s.x+crossing+7,category='解谜',name='古迹修复')
        track = Tracker({1:s,2:other} if crossing>0 else {1:s})
        p = pose(s,dx,0,.61)
        for at in (1.,1.2):
            assert not track.feed(EMPTY,p,False,at,set())
        assert track.street_watch or track.watch
        track.record_position(pose(s,crossing,0),1.3)
        for at in (1.45,1.7):
            assert not track.feed(paid(loot),p,False,at,{2})
    near,far = pose(box,1,-1),pose(box,0,-9)
    cash = [row for row in paid(STANDARD)[2] if not row.endswith('×2')]
    money = [[],[],cash,[]]
    check(t,[(0,far,EMPTY),(.2,near,EMPTY),(.4,near,EMPTY),(.6,near,money),(.8,near,money)],
          next(n for n,s in t.chests.items() if s==box))
    for extra in (['物品×2','纸质书签×2'],['万物研究×2','材料×2'],['万物研究纸质书签×2','材料×2'],['×2','×2']):
        wrong = [[],[],cash+extra,[]]
        check(t,[(0,far,EMPTY),(.2,far,EMPTY),(.4,far,wrong),(.6,far,wrong)])
    print('PASS intervening source or jump, return to original strong check, unrelated extra rows rejected')


def distance_and_time(t: Tracker) -> None:
    mail = next(s for s in t.street.values() if s.category=='邮筒')
    box = next(s for n,s in t.chests.items() if s.category=='精工' and t.isolated_chest(n))
    for s,loot,score,edge,end in ((mail,BASIC,.55,7,16),(box,STANDARD,.45,10,24)):
        s = replace(s,x=round(s.x),y=round(s.y))
        track = Tracker({1:s})
        def step(at: float,d: int,rows: Rows=EMPTY) -> Step:
            return at,pose(s,d,0,score),rows
        start = [step(0,edge),step(.2,edge)]
        rows = paid(loot)
        move = [step(.5,12),step(.8,16,rows)]
        check(track,start+move+[step(1.,end,rows)],1)
        mailbox = s.category=='邮筒'
        check(track,start+move+[step(1.,end+1,rows)],None if mailbox else 1)
        late = [step(.2+i*.5,12) for i in range(1,7)]
        check(track,start+late+[step(3.39,16,rows),step(3.6,16,rows)],1)
        check(track,start+late+[step(3.41,16,rows),step(3.6,16,rows)],None if mailbox else 1)
        weak = [(at,replace(f,score=score-.01),data) for at,f,data in start]
        check(track,weak+move+[step(1.,end,rows)])
        if mailbox:
            continue
        check(track,start+[step(.5,18,rows),step(.8,24,rows)],1)
        check(track,start+[step(.5,19,rows),step(.8,24,rows)],1)
        walk = start+[step(.2+i*.5,10+i) for i in range(1,9)]
        check(track,walk+[step(4.7,24,rows),step(5.,28,rows)],1)
        check(track,walk+[step(4.71,24,rows),step(5.,28,rows)])
        check(track,walk+[step(4.7,25,rows),step(5.,28,rows)])
        check(track,walk+[step(4.7,24,rows),step(5.,29,rows)])
        check(track,walk+[step(4.7,24),step(5.,26)])
        check(track,[step(0,11),step(.2,11),step(.5,12,rows),step(.8,13,rows)])
        partial = [[],[],['盎司×2000'],[]]
        fade = [step(.5+i*.5,14,partial) for i in range(4)]
        check(track,start+fade+[step(2.4,18,rows),step(2.69,18,rows)],1)
        check(track,start+fade+[step(2.4,18,rows),step(2.71,18,rows)])
    print('PASS score, first/last reward radii, mailbox 3.2s, offset chest 4.5s, 2.2s merge limits')


def closeup_guards(t: Tracker) -> None:
    box = next(s for s in t.codes.values() if not s.underground)
    p = pose(box,1,-2)
    good = paid(PRECIOUS)
    gap = [(0,None,EMPTY),(.42,None,EMPTY),(.85,None,EMPTY)]
    back = [(1.1,p,EMPTY)]
    reward = [(1.3,p,good),(1.6,p,good)]
    action = [[],[],[],['开锁']]
    track = Tracker({1:box})
    for other in ([[],[],[],['交谈']],[['密码错误'],[],[],[]],[['上的游戏','移动小球到指定位置'],[],[],[]]):
        check(track,gap[:1]+[(.2,None,other)]+gap[1:]+back+reward)
        check(track,gap+[(1.1,p,other)]+reward)
        check(track,gap+back+[(1.2,p,other)]+reward)
        check(track,[(0,p,action),(.6,p,other)]+reward)
    for kind in ('珍藏','密码箱','保险箱'):
        nearby_box = replace(box,category=kind,x=box.x+6)
        other = Tracker({1:box,2:nearby_box})
        check(other,gap+back+reward,done=(2,))
        check(other,[(0,p,action)]+reward,done=(2,))
    for steps in ([(0,p,[[],[],good[2],['开锁']])],[(0,p,[[],[],[],['开锁成功']])],
                  [(0,None,EMPTY),(.2,None,EMPTY),(.4,None,EMPTY)]+back,
                  gap+[(1.,replace(p,score=.59),EMPTY)]+back,
                  gap[:1]+[(.2,None,[[],['密码错误'],[],[]])]+gap[1:]+back,
                  gap[:1]+[(.2,None,good)]+gap[1:]+back,
                  gap+[(1.1,p,[[],['任务完成'],[],[]])]):
        check(track,steps+reward)
    check(track,[(0,p,action),(.2,p,action),(89,p,good),(89.5,p,good)],1)
    check(track,[(0,p,action),(.2,p,action),(89.9,p,good),(90.1,p,good)])
    check(track,[(0,p,action),(.5,p,good)])
    check(track,[(0,p,action),(.5,p,[[],[],good[2][:2],[]]),(.7,p,[[],[],good[2][-1:],[]])],1)
    print('PASS closeup interruptions, rejected actions, consecutive exact reads, precious neighbors and fixed 90s')


def offset_images(t: Tracker) -> None:
    n,s = next((n,s) for n,s in t.chests.items() if s.category=='基础' and t.isolated_chest(n))
    p,q = pose(s,10,0,.45),pose(s,17,0,.45)
    start = [(0,p,EMPTY),(.2,p,EMPTY)]
    one = [[],[],['反应釜晶体×5'],[]]
    for rows in ([one],[EMPTY,EMPTY],[one,one],[paid(BASIC)]):
        check(t,start+[(.5+i*.2,q,r) for i,r in enumerate(rows)],tier=0,tier_at=.5)
    check(t,start+[(.5,q,paid(BASIC)),(.7,q,paid(BASIC))],n,tier=0,tier_at=.5)
    p,q = pose(s,9,0,.72),pose(s,6,0,.72)
    # 首帧奖励恰好回圈也要保留偏移复核，不能靠一次图像判档提前落账。
    paid_inside = [(0,p,EMPTY),(.2,p,EMPTY),(.4,q,paid(BASIC))]
    check(t,paid_inside,tier=0,tier_at=.4)
    assert t.watch and t.watch.offset
    check(t,paid_inside+[(.6,q,paid(BASIC))],n,tier=0,tier_at=.4)
    bright = [[],[],['反应釜晶体×5','盎司×0','万物研究×2','纸质书签×2'],[]]
    for drift in ([],[(.3,p,EMPTY[:3]),(.4,p,one[:3])]):
        check(t,[(0,p,EMPTY),(.2,q,EMPTY)]+drift)
        assert t.feed(bright,q,False,10.5,set(),0,True)==(n,'开箱动画和新奖励')
    print('PASS strict offset images, immediate animation after entering normal range and brief drift')


def closeup_neighbor(t: Tracker) -> None:
    code,box = BY_ID['SF0201'],BY_ID['FC0201']
    p = pose(t.chests[box],1,-1)
    assert t.near_lock(p,False)==code and t.reward_ids(p)==(box,)
    start = GAP+[(1.25,p,EMPTY)]
    rows = paid(STANDARD)
    reward = [(1.5,p,rows),(1.75,p,rows)]
    for tier in (1,None,2):
        check(t,start+reward,tier=tier,tier_at=1.5)
        check(t,start+reward[:1],tier=tier,tier_at=1.5)
        assert t.lock is None and not t.code_exit
    check(t,start+reward,tier=1,tier_at=1.5,done=(box,))
    check(t,start[3:]+reward,tier=1,tier_at=1.5)
    check(t,start+reward[:1]+[(1.6,p,EMPTY)]+reward[1:],tier=1,tier_at=1.5)
    fake = [[],[],[r if not r.endswith('×2') else '材料×2' for r in rows[2]],[]]
    check(t,start+[(1.5,p,fake),(1.75,p,fake)])
    for amounts in (STANDARD,PRECIOUS):
        data = paid(amounts)
        check(t,start+[(1.3,p,[[],['开锁'],[],[]]),(1.5,p,data),(1.75,p,data)])
        check(t,start)
        t.record_position(replace(p,x=p.x+12),11.3)
        for at in (11.5,11.75):
            assert not t.feed(data,p,False,at,set())
    check(t,start)
    assert t.code_exit and t.lock is None
    assert not t.feed([[],[],[],['开锁']],p,False,11.5,set()) and t.lock==(code,11.5) and not t.code_exit
    check(t,start)
    assert not t.feed(OPEN,p,False,11.5,set()) and t.chest and not t.code_exit
    assert t.feed(rows,p,False,11.75,set())==(box,'开箱文字奖励')
    check(t,start)
    t.reset(keep_lock=True)
    assert not t.code_exit
    lock = replace(t.codes[code],x=p.x,y=p.y)
    inside,outside = pose(lock,7,0),pose(lock,11,0)
    for kind,q,data in (('包裹',inside,PARCEL),('基础',outside,paid(BASIC)),('邮筒',outside,paid(BASIC))):
        track = Tracker({1:lock,2:replace(lock,x=lock.x+14,category=kind)})
        check(track,start+[(1.4,inside,EMPTY),(1.6,q,EMPTY),(1.8,q,EMPTY),(2.,q,data),(2.2,q,data)],2)
    print('PASS adjacent box requires button, code exit leaves normal chest, parcel and mailbox available')


def code_noise(t: Tracker) -> None:
    n,s = next((n,s) for n,s in t.codes.items() if not s.underground)
    p = pose(s,1,-2)
    reward = [(1.5,p,paid(PRECIOUS)),(1.75,p,paid(PRECIOUS))]
    for row in ('0','0 、','盎司×1000','物品×2','声望2/0'):
        expect = n if row.startswith('0') else None
        noise = [[],[],[row],[]]
        action = [(0,p,[[],[],[row],['开锁']])]
        check(t,action)
        assert bool(t.lock)==(expect is not None)
        check(t,action+reward,expect)
        check(t,GAP[:1]+[(.5,None,noise)]+GAP[2:]+[(1.25,p,EMPTY)]+reward,expect)
        check(t,GAP+[(1.25,p,noise)]+reward,expect)
    print('PASS single OCR speck at action, during closeup or return, real amounts and fractions rejected')


def switch_to_parcel(t: Tracker) -> None:
    mail,parcel = BY_ID['MB0002'],BY_ID['LP0005']
    a,b = pose(t.street[mail],-2,3),pose(t.street[parcel],2,-3)
    assert t.near_street(a,False)==mail and t.near_street(b,False)==parcel
    start = [(0,a,EMPTY),(.3,a,EMPTY)]
    check(t,start+[(.55,b,EMPTY),(.8,b,PARCEL)],parcel)
    check(t,start+[(.55,b,PARCEL)])
    print('PASS mailbox to parcel preserves first blank, no carry-over credit')


def closeup_items(t: Tracker) -> None:
    n,s = next((n,s) for n,s in t.codes.items() if not s.underground)
    p = pose(s,1,-2)
    start = GAP+[(1.25,p,EMPTY)]
    full = paid(PRECIOUS)
    cash = [row for row in full[2] if not row.endswith('×2')]
    for extras in ([],['万物研究×2'],['万物研究×2','纸质书签×2','物品×2']):
        partial = [[],[],cash+extras,[]]
        for a,b in ((partial,partial),(partial,full),(full,partial)):
            check(t,start+[(1.5,p,a),(1.75,p,b)])
    check(t,start+[(1.5,p,full),(1.75,p,full)],n)
    print('PASS passive precious confirmation needs exactly two x2 rows on both frames')


def abandon_code(t: Tracker) -> None:
    code,box = BY_ID['SF0201'],BY_ID['FC0201']
    p,q = pose(t.codes[code],1,-1),pose(t.chests[box],1,-1)
    action = [[],[],[],['开锁']]
    t.reset()
    assert not t.feed(action,p,False,10.,set()) and t.lock==(code,10.)
    for at in (10.5,10.8):
        event = t.feed(paid(STANDARD),q,False,at,set(),1)
        assert event is None and not t.lock and not t.code_exit
    assert not t.feed([[],['密码正确'],[],[]],p,False,11.,set())
    assert not t.feed(OPEN,q,False,11.7,set())
    assert t.feed(paid(STANDARD),q,False,12.,set())==(box,'开箱文字奖励')
    assert not t.feed(action,p,False,13.,set()) and t.lock==(code,13.)
    assert not t.feed(paid(PRECIOUS),p,False,13.5,set())
    assert t.feed(paid(PRECIOUS),p,False,13.8,set())==(code,'密码箱开启奖励')
    print('PASS adjacent standard reward cancels 90s code wait, only a new unlock can confirm the code')


if __name__=='__main__':
    data = json.loads((BASE/'chests.json').read_text('utf8'))['points']
    tracker = Tracker(Planner(data).spots)
    parcels(tracker)
    mailboxes(tracker)
    passwords(tracker)
    walls(tracker)
    chests(tracker)
    between_scans(tracker)
    distance_and_time(tracker)
    closeup_guards(tracker)
    offset_images(tracker)
    closeup_neighbor(tracker)
    code_noise(tracker)
    switch_to_parcel(tracker)
    closeup_items(tracker)
    abandon_code(tracker)
