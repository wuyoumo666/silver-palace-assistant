"""用地表点位和实测偏移回放吸引开箱，不截图、不写玩家进度。"""
import time
from dataclasses import replace
from queue import Queue
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
from preview_ui import create
from test_recognition import PAIR, LOOT, START, frame
from locator import Fix
from atlas_data import BY_ID
from observations import HAS_TEMPLATES
from task_tracker import chest_loot, BASIC, Tracker

SOLO = Fix(2420,315,10,.54)
ROOF = Fix(2294,325,0,.76)
MIXED = Fix(2079,1219,0,.8)
LOW = ['反应釜晶体 ×5','盎司 ×1000','×2','×2','声望 ×10']
BLANK = frame(),None
BEFORE = [BLANK,BLANK]
BASIC_PAY = frame(loot=LOW),0
FINE_PAY = frame(loot=LOOT),1


def replay(spots,pose,events,done=()):
    tracker = Tracker(spots)
    results = []
    for i,(regions,tier,*position) in enumerate(events):
        fix = position[0] if position else pose
        event = tracker.feed(regions,fix,False,10+i*.26,set(done).union(results),tier)
        if event:
            results.append(event[0])
    return results


def attraction(spots):
    assert chest_loot(LOW)==BASIC
    assert chest_loot(['反应釜晶体','×5','盎司','×1,000','声望','×10'])==BASIC
    partial = frame(loot=LOW[:1]),None
    image = frame(),0
    assert replay(spots,SOLO,BEFORE+[partial,(*image,None),image])==[BY_ID['BC0004']]
    assert replay(spots,SOLO,BEFORE+[image,partial])==[BY_ID['BC0004']]
    split = [(frame(loot=[row]),None) for row in LOOT]
    assert not replay(spots,ROOF,BEFORE+split)
    assert replay(spots,ROOF,BEFORE+split+split[-1:])==[BY_ID['FC0406']]
    assert replay(spots,ROOF,BEFORE+split[:1]*5+split[1:]+split)==[BY_ID['FC0406']]
    assert not replay(spots,ROOF,BEFORE+split[:1]*9+split[1:]+split)
    for events in ([partial,BLANK,image], [partial,FINE_PAY,image],
                   [image,(frame(),1),image], [partial,(frame(banner='任务完成'),0)],
                   [image,(*image,ROOF)], [partial,(*image,replace(SOLO,x=2390))]):
        assert not replay(spots,SOLO,BEFORE+events),events
    print('PASS delayed image, split OCR, occlusion, stale, mixed amounts, task, teleport')


def neighbors(spots):
    fc = BY_ID['FC0506']
    one = frame(loot=LOOT[:1]),1
    two = frame(loot=LOOT[1:2]),None
    for p in (PAIR,replace(PAIR,x=2065,angle=229,score=.68)):
        assert replay(spots,p,BEFORE+[one,(*two,None),FINE_PAY])==[fc]
        assert replay(spots,p,BEFORE+[one,(*one,replace(p,x=2062))])==[fc]
        assert not replay(spots,p,BEFORE+[FINE_PAY]*3,{fc})
        for events in ([BLANK]*8, [one], [(frame(),1)]*2, [(frame(loot=LOOT),None)]*2,
                       [one,BASIC_PAY,FINE_PAY], [one,(frame(loot=LOW[:1]),1),FINE_PAY],
                       [one,(frame('撬锁'),1),FINE_PAY], [BASIC_PAY]*3,
                       [(*BASIC_PAY,replace(p,x=2062))]*3):
            assert not replay(spots,p,BEFORE+events),events
        assert not replay(spots,p,[FINE_PAY]+BEFORE+[FINE_PAY]*3)
        assert not replay(spots,p,BEFORE+[BASIC_PAY]*2,{BY_ID['BC0510']})
    edge = replace(PAIR,x=2062)
    assert not replay(spots,edge,[(START,None),BASIC_PAY])
    approach = [(*BLANK,edge)]*2
    assert replay(spots,PAIR,approach+BEFORE+[FINE_PAY])==[fc]
    assert not replay(spots,PAIR,approach+[BLANK,FINE_PAY,FINE_PAY])
    for pay,name in [(BASIC_PAY,'BC0115'),(FINE_PAY,'FC0103')]:
        n = BY_ID[name]
        assert replay(spots,MIXED,BEFORE+[pay]*3)==[n]
        assert replay(spots,MIXED,[(START,None),(pay[0],None)])==[n]
        assert not replay(spots,MIXED,[(START,None),(frame(),1-pay[1]),(pay[0],None)])
        assert not replay(spots,MIXED,BEFORE+[pay]*3,{n})
    print('PASS mixed tiers, two basics, offset, walking away, already collected, prompt and attraction')


def controller(r,g):
    r.live = True
    r.fix = PAIR
    r.reader = SimpleNamespace(busy=False,failed=False,results=Queue(),close=lambda:None)
    r.reader.submit = lambda parts,meta:r.reader.results.put((regions,meta))
    real = Image.open('work/reward_sample/11770_110107_0_r.png').convert('L')
    blank = Image.new('L',real.size)
    ui = SimpleNamespace(GetForegroundWindow=lambda:42)
    parts = [None,None,Image.new('L',(340,474)),None]
    with patch.dict(g,gui=ui,game=lambda:(42,3200,2000,1.66),task_regions=lambda *_,skip=():parts,
                    capture=lambda **kw:strip,chest_scene=lambda *_:None),patch('time.monotonic') as clock:
        for i in range(6):
            clock.return_value = 100+i*.31
            strip,regions = (blank,frame()) if i<2 else (real,frame(loot=LOOT))
            r.read_tasks(42)
    assert r.done==[BY_ID['FC0506']] and len(r.history)==1,r.history
    r.observer.arm(BY_ID['BC0508'],time.monotonic())
    with patch.object(r.observer,'read_reward',return_value=BY_ID['BC0508']),patch.dict(g,capture=lambda **kw:real):
        r.check_reward(False)
    assert r.done==[BY_ID['FC0506']]
    print('PASS real reward strip through adjacent scan, no prompt or scene, no double count or edge bypass')


if __name__=='__main__':
    r,g,tmp = create()
    try:
        attraction(r.plan.spots)
        neighbors(r.plan.spots)
        if HAS_TEMPLATES:
            controller(r,g)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
