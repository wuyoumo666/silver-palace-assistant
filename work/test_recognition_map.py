"""用整张地图和模拟奖励检查点位归属。无读屏、无存档写入，不衡量 OCR 命中率。"""
import json
import math
import sys
from collections import Counter
from dataclasses import replace
from itertools import product

sys.path.insert(0,'outputs')
from atlas_data import INFO
from explore import CHESTS, Planner, Spot
from locator import BASE, Fix
from task_tracker import BASIC, CHEST_LOOT, HIGH, HIGH_SAFES, STANDARD, Tracker

OFFSETS = ((0,0),(1,-1),(-1,1),(4,1),(-4,-2),(0,4),(7,0),(-7,0),(0,-7),(0,7))
EMPTY = [[],[],[],[]]
OPEN = [[],[],[],['开启宝箱']]


def interaction(n: int,s: Spot) -> list:
    if s.category=='密码箱':
        return [[[],[],[],['输入密码']],EMPTY,[[],['密码正确'],[],[]]]
    if s.category=='包裹':
        return [EMPTY,EMPTY,[[],[],['获得迷失包裹×1'],[]]]
    if s.category in CHESTS:
        amounts = CHEST_LOOT[s.category]
    elif s.category=='邮筒':
        amounts = BASIC
    else:
        amounts = HIGH if n in HIGH_SAFES else STANDARD
    rows = [('反应釜' if k=='晶体' else '')+k+'×'+str(v) for k,v in amounts.items()]
    paid = [[],[],rows,[]]
    start = EMPTY if s.category=='邮筒' else OPEN
    return [start,start,paid,paid]


def replay(t: Tracker,pose: Fix,events: list) -> int | None:
    t.reset()
    for i,regions in enumerate(events):
        hit = t.feed(regions,pose,False,1+i*.32,set())
        if hit:
            return hit[0]
    return None


def parcel_routes(t: Tracker):
    paid = [[],[],['迷失包裹×1'],[]]
    invalid = {'task':[[],[],['交付迷失包裹×1'],[]],'quantity':[[],[],['迷失包裹×1','0'],[]],'quiet':EMPTY}
    runs = correct = negative = 0
    for n,s in t.street.items():
        if s.category!='包裹':
            continue
        end = Fix(round(s.x)-1,round(s.y)-1,0,.73)
        if s.underground:
            t.reset()
            assert not t.feed(EMPTY,end,True,10,set())
            hit = t.feed(paid,end,True,10.32,set())
            assert hit and hit[0]==n
            continue
        for dx,dy in product((-1,0,1),repeat=2):
            length = math.hypot(dx,dy)
            if not length:
                continue
            outer,mid,near = [Fix(round(s.x)+round(dx*d/length),round(s.y)+round(dy*d/length),0,.75)
                              for d in (11,7,4)]
            for case in ('pickup','stale','no_prior','covered','done','weak',*invalid):
                t.reset()
                if case!='no_prior':
                    assert not t.feed(paid if case=='stale' else EMPTY,outer,False,10,set())
                t.record_position(None if case=='covered' else mid,10.1)
                t.record_position(replace(near,score=.35) if case=='weak' else near,10.2)
                hit = t.feed(invalid.get(case,paid),end,False,10.32,{n} if case=='done' else set())
                if case!='pickup':
                    assert not hit,(INFO[n]['id'],case,dx,dy)
                    negative += 1
                    continue
                assert not hit or hit[0]==n,(INFO[n]['id'],dx,dy)
                runs += 1
                correct += int(bool(hit))
    assert runs and correct>=.95*runs
    print('LP simulated entries',correct,'/',runs,'wrong 0, rejected controls',negative)


def sweep():
    points = json.loads((BASE/'chests.json').read_text('utf8'))['points']
    t = Tracker(Planner(points).spots)
    correct,skipped = Counter(),Counter()
    passes = 0
    for n,s in {**t.chests,**t.safes,**t.codes,**t.street}.items():
        if s.underground:
            continue
        events = interaction(n,s)
        for dx,dy in OFFSETS:
            p = Fix(round(s.x)+dx,round(s.y)+dy,0,.76)
            if math.hypot(p.x-s.x,p.y-s.y)>8:
                continue
            hit = replay(t,p,events)
            assert hit is None or hit==n,(INFO[n]['id'],dx,dy,INFO[hit]['id'])
            if hit is None:
                skipped[s.category] += 1
            else:
                correct[s.category] += 1
            if s.category in ('保险箱','密码箱'):
                assert replay(t,p,[EMPTY]*4) is None
                passes += 1
    assert all(correct[k] for k in (*CHESTS,'保险箱','密码箱','包裹','邮筒'))
    print('PASS map offsets, correct',sum(correct.values()),'skipped',sum(skipped.values()),
          'wrong 0, quiet lock positions',passes)
    parcel_routes(t)


if __name__=='__main__':
    sweep()
