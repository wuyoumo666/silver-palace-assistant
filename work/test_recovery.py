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

FC = BY_ID['FC0406']
BC = BY_ID['BC0004']
NEXT = BY_ID['FC1013']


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
        evidence(r.plan.spots)
        controls(r,g)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
