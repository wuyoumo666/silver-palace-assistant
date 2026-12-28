"""按 SK0901 实测飞行偏移检查节庆箱。模拟奖励与遮挡，不读屏。"""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image
from preview_ui import create
from atlas_data import BY_ID
from locator import Fix
from task_tracker import Tracker


SK = BY_ID['SK0901']
BLANK = [[],[],[]]
FIRST = [[],[],['反应釜晶体','×5','盎司','×1000','万物研究×2','纸质书签×2']]
GAIN = [[],['声望值 +10'],['盎司×0','万物研究×2','纸质书签×2']]
FULL = [[],[],FIRST[2]+['声望×10']]
FINE = [[],[],['反应釜晶体×10','盎司×2000','声望×20']]
FLIGHT = [(10,-1.5),(8,-3.5),(6,-5.5),(2,-4.5),(1,-2.5),(-1,.5),(-4,-.5),(-7,-2.5),(-10,-3.5)]


def fly(t,spot,rows,*,done=(),four=False):
    t.reset()
    hits = []
    for i,((dx,dy),data) in enumerate(zip(FLIGHT,rows,strict=True)):
        fix = Fix(spot.x+dx,spot.y+dy,0,.7)
        event = t.feed(data+[[]] if four else data,fix,False,10+.35*i,set(done))
        if event:
            hits.append(event)
    return hits


def sweep(t):
    assert len(t.festivals)==30 and not t.chests.keys() & t.festivals.keys()
    flight = [BLANK]*4+[FIRST,GAIN]+[FULL]*3
    for n,s in t.festivals.items():
        expected = [] if n==BY_ID['SK0101'] else [(n,'节庆宝箱奖励')]
        assert fly(t,s,flight,four=True)==expected,n
        assert not fly(t,s,[BLANK]*9,four=True)
        assert not fly(t,s,[FULL]*9)
        assert not fly(t,s,flight,done={n})
    assert not fly(t,t.festivals[BY_ID['SK0101']],flight,done={BY_ID['BC0105']},four=True)
    print('PASS SK0901 offsets across 30 sites: 29 correct, SK0101 skipped, wrong 0; pass-by, stale, done rejected')


def boundaries(spots):
    t = Tracker(spots)
    s = t.festivals[SK]
    def pos(dx,score=.7):
        return Fix(s.x+dx,s.y,0,score)
    def start():
        t.reset()
        assert not t.feed(BLANK,pos(14),False,10,set())
        assert not t.feed(BLANK,pos(8),False,10.3,set())
    start()
    assert not t.feed(FIRST,pos(3),False,10.6,set())
    t.record_position(pos(-7),10.8)
    assert t.feed(GAIN,pos(-16),False,11,set())==(SK,'节庆宝箱奖励')
    start()
    assert not t.feed(FIRST,pos(8),False,10.6,set(),0)
    assert t.feed(FIRST,pos(4),False,11,set())==(SK,'节庆宝箱奖励')
    bad = [[],[],['反应釜晶体×20','盎司×4000','声望×40']]
    for first,dx,tier in ((FIRST,9,None),(FINE,3,None),(bad,3,None),(FIRST,3,1),(FIRST,3,2),
                          ([[],['任务完成'],FULL[2]],3,0),(FULL+[['开启宝箱']],3,None)):
        start()
        assert not t.feed(first,pos(dx),False,10.6,set(),tier)
        assert not t.feed(FULL,pos(2),False,11,set())
    for miss in (None,pos(1,.59),pos(-17)):
        start()
        assert not t.feed(FIRST,pos(3),False,10.6,set())
        t.record_position(miss,10.8)
        assert not t.feed(GAIN,pos(1),False,11,set())
    for case in ('late','far','reset','under','no-books','one-number'):
        start()
        assert not t.feed(FIRST,pos(4),False,10.6,set())
        if case=='reset':
            t.reset()
        if case=='late':
            for i in range(1,7):
                t.record_position(pos(2-i),10.6+.5*i)
        rows = [[],GAIN[1],[]] if case=='no-books' else FIRST if case=='one-number' else GAIN
        assert not t.feed(rows,pos(17 if case=='far' else -5),case=='under',13.61 if case=='late' else 11,set())
    print('PASS 14/8/16px, two reads, banner and image paths; wrong tiers, stale, timeout, occlusion and loss rejected')


def neighbors(spots):
    s = spots[SK]
    for category in ('基础','邮筒','节庆箱','保险箱'):
        t = Tracker({SK:s,42:replace(s,x=s.x-17,category=category)})
        for i,(dx,rows) in enumerate(((12,BLANK),(7,BLANK),(1,FIRST))):
            assert not t.feed(rows,Fix(s.x+dx,s.y,0,.7),False,10+i*.3,set())
        t.record_position(Fix(s.x-10,s.y,0,.7),10.7)
        assert not t.feed(GAIN,Fix(s.x-5,s.y,0,.7),False,11,set())
    t = Tracker(spots)
    b = BY_ID['BC0105']
    p = Fix(spots[b].x,spots[b].y,0,.7)
    for i,rows in enumerate([BLANK,BLANK,FULL,FULL]):
        assert not t.feed(rows+[[]],p,False,10+i*.3,set(),0 if i>=2 else None)
    t.reset()
    assert not t.feed(BLANK+[['开启宝箱']],p,False,20,set())
    assert t.feed(FULL+[[]],p,False,20.3,set())[0]==b
    print('PASS intermediate reward sources, SK0101/BC0105 passive ambiguity, explicit ground chest retained')


def controller(r,g):
    s = r.plan.spots[SK]
    r.fix = Fix(s.x+14,s.y,0,.7)
    parts = [Image.new('L',sz) for sz in ((528,360),(760,380),(340,474))]
    r.reader = Mock()
    r.next_scan = 100.29
    with patch.dict(g,gui=SimpleNamespace(GetForegroundWindow=lambda:42),task_regions=Mock(return_value=parts)):
        r.schedule_scan(42,100.)
        assert r.fast_target==SK and abs(r.next_scan-100.16)<1e-6
        g['task_regions'].assert_called_once_with([])
        assert r.reader.submit.call_args.args[0]==parts
    r.stop_reader()
    for enabled in (False,True):
        r.pad.chests = enabled
        r.tracker.reset()
        for i,(dx,rows) in enumerate(((14,BLANK),(7,BLANK),(3,FIRST),(-2,GAIN),(-4,FULL))):
            r.apply_text(rows,Fix(s.x+dx,s.y,0,.7),False,110+i*.32)
        assert r.done==([SK] if enabled else []) and len(r.history)==int(enabled)
    assert r.history[0][:2]==[SK,'节庆宝箱奖励'] and not r.inferred
    r.restore(SK)
    assert not r.history and not r.done and SK in r.tracker.suppressed
    print('PASS 160ms approach, banner and reward without button, chest switch, single history row and undo')


if __name__=='__main__':
    r,g,tmp = create()
    try:
        sweep(r.tracker)
        boundaries(r.plan.spots)
        neighbors(r.plan.spots)
        controller(r,g)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
