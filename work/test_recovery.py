"""只在临时进度中回放实测点位、模拟奖励和模拟按键。"""
import json
from dataclasses import replace
from unittest.mock import patch
from preview_ui import create
from test_attraction import SOLO, ROOF, LOW, LOOT, BLANK, BEFORE, replay, MIXED
from test_recognition import frame, START, PAIR
from task_tracker import Tracker
from atlas_data import BY_ID
from gamepad import BUTTONS, Controls
from locator import Fix

FC = BY_ID['FC0406']
BC = BY_ID['BC0004']
NEXT = BY_ID['FC1013']
RUN = BY_ID['FC1106']
ORIGIN = Fix(1661,1637,328,.686)


def delayed_run(spots):
    def step(dx,rows=()):
        return frame(loot=rows),None,replace(ORIGIN,x=ORIGIN.x+dx)
    run = [step(dx) for dx in range(6,42,6)]
    reward = [step(42,LOOT),step(45,LOOT)]
    for start in (BEFORE,[(START,None)]):
        for dx in (-1,0,1):
            p = replace(ORIGIN,x=ORIGIN.x+dx)
            assert replay(spots,p,start+run+reward)==[RUN]
            assert not replay(spots,p,start+run+reward,{RUN})
            assert not replay(spots,p,start+run+[step(42,LOW)]*2)
            assert not replay(spots,p,start+run+[step(42,LOOT[:2])]*2)
            assert not replay(spots,p,start+run+[step(36)]*8+reward)
            assert not replay(spots,p,start+run+[step(45),step(51,LOOT)]*2)
            assert not replay(spots,p,start+run[:2]+[(frame(),None,None)]+run[2:]+reward)
            assert not replay(spots,p,start+run[:2]+run[5:]+reward)
            assert not replay(spots,p,start+run+[(frame(banner='任务完成'),None)]+reward)
        for category in ('基础','精工','保险箱','密码箱'):
            pair = {RUN:spots[RUN],42:replace(spots[RUN],x=1683,category=category)}
            assert not replay(pair,ORIGIN,start+run+reward,{42})
    assert not replay(spots,ORIGIN,BEFORE+run)
    assert not replay(spots,ORIGIN,BEFORE+run+reward[:1])
    print('PASS FC1106 late first reward, run offsets, prompt or missed, timeout, jump, cover, adjacent chest and lock')


def overlapping_lock(spots):
    n = BY_ID['BC1107']
    for x in (1688,1689,1690):
        p = Fix(x,1615,0,.72)
        assert replay(spots,p,[(START,None),(frame(loot=LOW),None)])==[n]
        assert not replay(spots,p,BEFORE+[(frame(loot=LOW),None)]*2)
        for rows in (LOOT,LOW[:2],[]):
            assert not replay(spots,p,[(START,None),(frame(loot=rows),None)])
        assert not replay(spots,p,[(START,None),(frame('撬锁'),None),(frame(loot=LOW),None)])
    assert replay(spots,replace(p,x=1692),[(START,None),(frame(loot=LOW),None,p)])==[n]
    precious = ['反应釜晶体×20','盎司×4000','声望×40']
    for category,lock,rows in (('精工','保险箱',LOOT),('珍藏','密码箱',precious),('珍藏','保险箱',precious)):
        pair = {n:replace(spots[n],category=category),42:replace(spots[BY_ID['SF1106']],category=lock)}
        assert not replay(pair,replace(p,x=1692),[(START,None),(frame(loot=rows),None,p)])
        outside = replace(p,x=1695)
        assert Tracker(pair).near_lock(outside,False) is None
        assert not replay(pair,p,[(START,None),(frame(loot=rows),None,outside)])
    print('PASS BC1107 with SF1106 overlap, same-tier locks, picking a lock, wrong or incomplete reward')


def image_and_text_overlap(r,g):
    from test_auto_scale import MINI
    with patch.dict(g,HAS_TEMPLATES=True),patch.object(r,'observe'),patch('time.monotonic') as clock:
        for key,dx,dy,rows in (('BC1107',7,0,LOW),('FC0201',0,7,LOOT)):
            r.reset_scan()
            n = BY_ID[key]
            s = r.plan.spots[n]
            start = Fix(round(s.x)+dx,round(s.y)+dy,0,.72)
            r.fix = Fix(round(s.x),round(s.y),0,.72)
            assert r.tracker.near_lock(start,False) is None and r.tracker.near_lock(r.fix,False)
            assert not r.tracker.feed(START,start,False,10,set())
            clock.return_value = 10.2
            r.tracker.record_position(r.fix,10.1)
            r.observer.arm(n,10.2)
            r.sync_candidates()
            assert r.tracker.chest==((n,),10.2) and r.observer.pending
            clock.return_value = 10.3
            r.track_chests(MINI,42,stationary=True)
            assert r.observer.pending and r.tracker.feed(frame(loot=rows),r.fix,False,10.5,set())[0]==n
        r.reset_scan()
    print('PASS image and text prompt timing and intervening distinct lock at both measured pairs')


def precious_run(spots):
    first = ['反应金品体x20','》《万物研究》x2','的镀金|x2','adx4000']
    second = ['反应金品体x20','物研究》拓x2','的镀金书签x2','盎司x4000','趣声望x40']
    for rows in (second,second[1:],second[:-1],['反应金品体x10',*second[1:]]):
        t = Tracker(spots)
        for at,x,y,score,data in [
                (1.48,1975,1586,.68,START),(2.46,1975,1586,.68,frame()),
                (3.23,1975,1586,.69,frame()),(3.97,1975,1586,.65,frame()),
                (4.37,1975,1588,.71,frame(banner='LEVEL',loot=first))]:
            assert not t.feed(data,Fix(x,y,0,score),False,at,set())
        data = frame(banner='EVEL 声望值+40 3040/4900',loot=rows)
        event = t.feed(data,Fix(1976,1590,0,.67),False,5.4,set())
        if rows in (second,second[1:]):
            assert event and event[0]==BY_ID['LC1101']
        else:
            assert not event
    print('PASS LC1101 measured OCR and timing, split crystal, incomplete and conflicting rewards')


def slow_reader(r,g):
    from queue import Queue
    from types import SimpleNamespace
    paid = frame(loot=LOOT)
    r.reader = SimpleNamespace(results=Queue(),busy=True,failed=False,close=lambda:None)
    with patch.dict(g,gui=SimpleNamespace(GetForegroundWindow=lambda:42)),patch('time.monotonic') as clock:
        for case in ('old','session','window','tier','task','cross','weak','partial','ok'):
            r.reset_scan()
            for i,data in enumerate([frame(),frame(),paid]):
                r.apply_text(data,ORIGIN,False,10+i*.3)
            for i in range(1,10):
                pos = replace(ORIGIN,x=1661+i*3)
                if case=='cross' and i==5:
                    pos = replace(ORIGIN,x=1689,y=1615)
                if case=='weak' and i==5:
                    pos = None
                r.tracker.record_position(pos,10.6+i*.3)
            clock.return_value = 14.1 if case=='old' else 13.
            rows = frame(loot=LOOT[:2]) if case=='partial' else paid
            if case=='task':
                rows = frame(banner='任务完成',loot=LOOT)
            meta = (10.9,41 if case=='window' else 42,r.scan_session-int(case=='session'),
                    replace(ORIGIN,x=1664),False,0 if case=='tier' else None,False)
            r.reader.results.put((rows,meta))
            r.read_tasks(42)
            assert r.done==([RUN] if case=='ok' else []),(case,r.done)
    r.stop_reader()
    r.save([])
    print('PASS slow OCR only verifies prior full reward, rejects expired, stale session, switch, conflict, ambiguous path')


def automatic(spots):
    for dx in (-1,0,1):
        p = replace(ROOF,x=ROOF.x+dx)
        partial = frame(loot=LOOT[:1])
        rest = frame(loot=LOOT[1:])
        paid = frame(loot=LOOT)
        events = [(partial,None,replace(p,x=2286)),(rest,None,replace(p,x=2280)),
                  (paid,None,replace(p,x=2274))]
        assert replay(spots,p,BEFORE+events)==[FC]
        assert replay(spots,p,BEFORE+[(paid,None,replace(p,score=.54))]*2)==[FC]
        overlap = (frame('开启宝箱',loot=LOOT[:1]),None)
        assert replay(spots,p,[(START,None),overlap,(rest,None)])==[FC]
        assert not replay(spots,p,[overlap,(rest,None)])
        assert not replay(spots,p,BEFORE+events[:1]+[(paid,None,replace(p,x=2273))]*2)
        assert not replay(spots,p,BEFORE+events[:1]+[(paid,None,replace(p,x=2240))]*2)
        assert not replay(spots,p,[(START,None),overlap,(frame(loot=LOW),None)])
        assert not replay(spots,p,BEFORE+events[:2]+[(frame(banner='任务完成'),None)])
    print('PASS late rows while running, weak position, lingering button, jumps and conflict')


def sprint(spots):
    paid = frame(loot=LOOT)
    for dx in (-1,0,1):
        p = replace(ROOF,x=ROOF.x+dx)
        def step(x,rows=()):
            return frame(loot=rows),None,replace(p,x=x+dx)
        run = [step(2287),step(2281)]
        delayed = [step(2276,LOOT),step(2272,LOOT)]
        assert replay(spots,p,BEFORE+run+delayed)==[FC]
        assert not replay(spots,p,BEFORE+delayed)
        assert not replay(spots,p,BEFORE+run+[(frame(),None,None)]+delayed)
        assert not replay(spots,p,BEFORE+run+[step(2276,LOOT[:2])]*3)
        assert not replay(spots,p,BEFORE+run+[(frame(),1,replace(p,x=2276))]*2)
        start = [(START,None)]+run+[step(2275)]
        assert replay(spots,p,start+[step(2268,LOOT)])==[FC]
        assert replay(spots,p,start+[step(2268,LOOT[:1]),step(2263,LOOT[1:])])==[FC]
        assert not replay(spots,p,start+[step(2268,LOOT[:2])])
        assert not replay(spots,p,start+[step(2268,LOW)])
        assert not replay(spots,p,start+[step(2268)]*12+[step(2268,LOOT)])
        assert not replay(spots,p,[(START,None),step(2268,LOOT)])
        assert not replay(spots,p,start+[(frame(banner='任务完成'),None,None),step(2268,LOOT)])
        assert not replay(spots,p,start+[(paid,None,replace(p,x=2268,score=.5))])
    print('PASS delayed first reward after continuous sprint, split rows, gaps, jumps and stale evidence')


def crossing(spots):
    a,b = BY_ID['FC1004'],BY_ID['FC1005']
    paid = frame(loot=LOOT)
    for dx in (-1,0,1):
        p = replace(ROOF,x=1287+dx,y=1572)
        q = replace(p,y=1586)
        path = [(START,None)]+[(frame(),None,replace(p,y=y)) for y in (1576,1580,1584,1586)]
        payment = [(paid,None,q)]*3
        assert not replay(spots,p,path+payment)
        assert not replay(spots,p,BEFORE+path[1:]+payment)
        assert not replay(spots,p,path+[(START,None,q)]+payment)
        assert not replay(spots,p,path+payment,{b})
        assert not replay(spots,p,path+[(paid,None,None)])
        assert not replay(spots,p,path+[(frame(),None,p),(paid,None,p)])
        assert replay(spots,p,[(START,None),(paid,None)]+[BLANK]*6+[(START,None,q)]+payment)==[a,b]
        other = {a:spots[a],b:replace(spots[b],category='基础')}
        assert replay(other,p,path+[(START,None,q),(frame(loot=LOW),None,q)])==[b]
    print('PASS two nearby chests, missed prompts, return, occlusion, fresh interactions and separate rewards')


def between_scans(r,g):
    from PIL import Image
    from test_auto_scale import MINI, PROMPT, REWARD
    a = BY_ID['FC1004']
    p = replace(ROOF,x=1287,y=1572)
    q = replace(p,y=1586)
    blank = Image.new('L',REWARD.size)
    missing = Image.new('L',PROMPT.size)
    with patch('time.monotonic') as clock:
        for second in (missing,PROMPT):
            r.reset_scan()
            with patch.dict(g,capture=lambda *args,**kw:strip if kw else tip):
                for at,pos,tip,strip in [(10,p,PROMPT,blank),(10.3,q,second,blank),(10.6,q,missing,REWARD)]:
                    clock.return_value = at
                    r.fix = pos
                    r.track_chests(MINI,42,stationary=True)
                    if at==10:
                        assert r.observer.pending and r.observer.candidates==(a,)
                assert not r.done and not r.tracker.recall(11,[])
        r.reset_scan()
        with patch.dict(g,HAS_TEMPLATES=False):
            for at,pos in [(20,p),(20.2,q),(20.4,p)]:
                clock.return_value = at
                r.fix = pos
                r.track_chests(MINI,42)
            # 文字识别稍后返回，两张截图的起点终点相同，中途经过的箱子仍须排除。
            r.apply_text(START,p,False,20)
            r.apply_text(frame(loot=LOOT),p,False,20.4)
            assert not r.done and not r.tracker.recall(21,[])
        r.reset_scan()
        assert not r.tracker.positions and not r.tracker.prompts
    print('PASS real image prompt and reward, competing chest between delayed OCR scans, reset')


def evidence(spots):
    def attempt(p,sequence,done=()):
        t = Tracker(spots)
        for i,(regions,tier) in enumerate(sequence):
            assert not t.feed(regions,p,False,10+.3*i,set(done),tier)
        return t
    two = frame(loot=LOOT[:2]),None
    for sequence in ([BLANK]*9,[two]+BEFORE+[two],BEFORE+[two,(frame(banner='任务完成'),None)],
                     BEFORE+[two,(frame(loot=LOW),None)],[(START,None),(frame('撬锁'),None)]):
        assert attempt(ROOF,sequence).recall(12,[]) is None
    assert attempt(ROOF,BEFORE+[two],[FC]).recall(11,[FC]) is None
    assert attempt(PAIR,BEFORE+[(frame(loot=LOW[:2]),0)]).recall(11,[]) is None
    assert attempt(MIXED,[(START,None)]).recall(11,[]) is None
    assert attempt(MIXED,BEFORE+[two]).recall(11,[])==BY_ID['FC0103']
    partial = [(START,None),(frame(loot=LOOT[:1]),None)]+[BLANK]*8
    persistent = BEFORE+[two]*8
    for seq in (partial,persistent):
        t = attempt(ROOF,seq)
        assert t.recall(25,[])==FC and t.recall(26,[]) is None
        assert attempt(ROOF,seq+[(frame(loot=LOW),None)]).recall(14,[]) is None
    t = attempt(ROOF,BEFORE+[two])
    assert t.recall(11,[])==FC and t.recall(26,[]) is None
    t.reset()
    assert not t.recall(12,[])
    t = attempt(ROOF,[(START,None)])
    t.feed(START,None,False,11,set())
    assert t.recall(11,[])==FC
    t.feed(START,SOLO,False,12,set())
    assert t.recall(12,[]) is None
    t = attempt(ROOF,[(START,None)])
    t.feed(frame(),None,False,16.3,set())
    t.feed(frame(loot=LOW)[:3],None,False,16.6,set())
    assert t.recall(17,[]) is None
    print('PASS no pass-by, stale rewards, failure, same-tier or old candidate')


def controls(r,g):
    pad,play = r.pad,r.play
    assert not pad.keys['recover'] and not any(m['recover'] for m in pad.bindings.values())
    pad.assign('recover',BUTTONS['RB']|BUTTONS['B'])
    assert '冲突' in pad.message and not pad.keys['recover']
    combo = BUTTONS['LT']|BUTTONS['R3']
    pad.assign('recover',combo)
    assert pad.keys['recover']==combo
    pad.bind_key('键盘','recover',119)
    assert not pad.bindings['键盘']['recover'] and '已用于' in pad.message
    pad.bind_key('键盘','recover',96)
    pad.bind_key('鼠标','recover',6)
    saved = Controls(pad.path)
    assert saved.keys==pad.keys and saved.bindings==pad.bindings
    r.ui.chests()
    r.manual(ROOF)
    r.live=True
    r.status='已定位'
    r.choose(NEXT)
    play.focus(42)
    r.frame_rect=(0,0,1920,1080)
    with patch('play.gui.GetForegroundWindow',return_value=42),patch.object(r.guide,'present'), \
            patch('time.monotonic') as clock:
        clock.return_value = 10
        r.render()
        assert play.targets()[0]==NEXT
        for i,data in enumerate((frame(),frame(),frame(loot=LOOT[:2]))):
            r.apply_text(data,ROOF,False,10+.3*i)
        assert play.recover_target(11)==FC and not r.done
        clock.return_value=12.5
        r.remind_recovery(12.5)
        assert 'FC0406' in r.notice and '可补记' in r.notice
        r.remind_recovery(13)
        assert r.diagnostics.path.read_text('utf8').count('待核对：新奖励')==1
        play.check(0,13)
        play.check(combo,13.1)
        assert 'FC0406' in play.hint
        play.check(combo,13.98)
        assert not r.done
        play.check(combo,14.2)
        play.check(combo,16)
        assert r.done==[FC] and r.history[-1][1]=='快捷补记'
        assert json.loads(g['SAVE'].read_text('utf8'))==[FC] and NEXT not in r.done
        play.check(0,16.1)
        play.check(pad.keys['undo'],16.2)
        play.check(pad.keys['undo'],17.3)
        assert not r.done and play.recover_target(18) is None
        r.tracker.remember((FC,),20,[],prompt=True)
        play.check(0,20)
        play.check(combo,20.1)
        r.tracker.remember((BC,),20.5,[],prompt=True)
        play.check(combo,21.3)
        assert not r.done
        play.check(0,22)
        play.check(combo,22.1)
        r.reset_scan()
        play.check(combo,23.3)
        assert not r.done
        for code in (96,6):
            r.tracker.reset()
            for i in range(3):
                r.apply_text(frame(),SOLO,False,30+i*.3,0 if i==2 else None)
            assert play.recover_target(31)==BC
            for moment,held in [(31,0),(31.1,code),(31.8,code),(32.2,code),(32.3,0)]:
                clock.return_value=moment
                with patch('hotkeys.down',side_effect=lambda k:k==held):
                    play.keys.poll(True,False)
                assert r.done==([] if moment<32 else [BC])
            r.restore(BC)
        r.apply_text(START,ROOF,False,40)
        assert play.recover_target(41)==FC
        r.apply_text(frame(loot=LOOT),ROOF,False,41.1)
        play.execute('recover',NEXT,None,42)
        assert r.done==[FC] and play.recover_target(42) is None
        r.restore(FC)
        r.apply_text(START,ROOF,False,45)
        r.toggle_option('chests')
        assert not play.recover_target(46) and not r.tracker.recent
        play.focus(None)
    print('PASS controller, mouse and keyboard hold, cancel on change, no double mark, undo and off')


def recovery_menu(r):
    from test_bar import click, labels
    import time
    r.ui.expanded = True
    r.render()
    click(r,80,258)
    click(r,420,420)
    assert r.pad.edit=='recover'
    r.pad.record(None)
    click(r,132,99)
    for x,kind in [(208,'键盘'),(413,'鼠标')]:
        click(r,x,436)
        assert r.pad.listening==(kind,'recover')
        r.pad.record(None)
    click(r,49,26)
    r.ui.chests()
    r.manual(ROOF)
    r.live = True
    r.tracker.remember((FC,),time.monotonic(),[],prompt=True)
    assert r.review_history([FC],42,FC)==[]
    r.play.execute('recover',NEXT,None,time.monotonic())
    assert r.done==[FC]
    r.live = False
    r.ui.records('自动')
    r.render()
    assert not any('快捷补记' in s for s in labels(r))
    click(r,198,93)
    assert any('快捷补记' in s and 'FC0406' in s for s in labels(r))
    click(r,535,148)
    assert not r.done and not r.history
    print('PASS recovery bindings, no inferred hiding, record source and restore')


if __name__=='__main__':
    r,g,tmp=create()
    try:
        recovery_menu(r)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
    r,g,tmp=create()
    try:
        automatic(r.plan.spots)
        sprint(r.plan.spots)
        delayed_run(r.plan.spots)
        overlapping_lock(r.plan.spots)
        image_and_text_overlap(r,g)
        precious_run(r.plan.spots)
        slow_reader(r,g)
        crossing(r.plan.spots)
        evidence(r.plan.spots)
        between_scans(r,g)
        controls(r,g)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
