"""仅在临时进度中测试路线、跨区、绕行提示和两次看清空地。"""
from dataclasses import replace
from unittest.mock import patch
from PIL import Image
from preview_ui import create
from atlas_data import BY_ID, ENTRIES, INFO, FLOORS
from island import Island
from explore import Planner
from locator import Fix
from quests import QIDS
from observations import Observer
from test_close_chests import scene, absent, p as cluster

A = BY_ID['BC0004']
B = BY_ID['BC0002']
HOME = Fix(2424,315,10,.74)
AWAY = Fix(2446,292,10,.74)
TARGET = BY_ID['BC0415']
NEAR = Fix(2081,490,0,.72)


def routes(r):
    plan = Planner(r.points)
    def first(pose,hidden=()):
        return plan.targets(pose,set(hidden),False)[0][1]
    assert first(HOME)==A and len(plan.route)==12
    assert first(replace(AWAY,score=.48))==A
    assert first(AWAY)==B
    plan.pinned=A
    assert first(AWAY)==A and first(HOME)==A and first(AWAY)==A
    nxt=plan.route[1]
    assert first(HOME,[A])==nxt and len(plan.route)==12 and A not in plan.route
    plan.enabled=False
    assert first(HOME)==A
    for x in (2435,2436,2434,2436):
        assert first(Fix(x,303,0,.8))==A
    assert first(AWAY)==B
    assert first(HOME,[A])!=A
    print('PASS 12 stops, measured diversion, weak fix, pin, refill and nearest jitter')


def area_welcome(r):
    p,hud = r.play,r.guide
    far,other = replace(NEAR,x=2058),Fix(1270,1711,288,.74)
    r.live,r.status,r.frame_rect = True,'已定位',(0,0,1760,990)
    p.focus(42)
    with patch('time.monotonic') as clock,patch('guide.gui.GetForegroundWindow',return_value=42), \
            patch.object(hud,'present'),patch.object(hud,'_map_ready',wraps=hud._map_ready) as maps:
        def step(t,pose):
            clock.return_value=t
            r.fix=pose
            p.expire()
            p.update_area(t)
            r.render()
        step(1,other)
        step(2.5,other)
        assert p.zone=='金融区' and not p.peek
        with patch.object(r,'current_area',return_value='未收录区域'):
            step(3,far)
            step(5,far)
            assert p.zone=='金融区' and not p.peek
        step(6,far)
        step(7,replace(far,score=.59))
        step(8,far)
        step(9.49,far)
        assert not p.peek and not p.area_note
        maps.reset_mock()
        step(9.5,far)
        assert p.peek=='area' and p.area_note=='您已进入 临河区'
        assert hud._head_args[1:]==(p.area_note,0,0) and hud.mood=='area'
        assert hud.goal==1 and hud.content[0]=='area' and hud.body.size==(352,84)
        maps.assert_not_called()
        assert 3.5<=p.peek_total<=4 and abs(p.peek_remaining(9.5+p.peek_total/2)-.5)<1e-6
        body=hud.body
        step(p.until-.01,replace(far,angle=130))
        assert hud.body is body
        step(p.until,far)
        assert not p.peek and not p.area_note and not hud.goal
        step(15,other)
        step(17,other)
        assert p.peek=='area'
        p.execute('map',*p.targets(),17)
        assert p.peek=='map' and not p.area_note
        step(18,far)
        step(19.5,far)
        assert p.peek=='map' and p.zone=='临河区'
        p.execute('map',*p.targets(),20)
        assert not p.peek and not p.area_note
        area_interrupts(r,step,far,other)
        area_priority(r,step,far,other)
    r.manual(None)
    print('PASS area debounce, exact title, first fix, unknown district, timeout, no map load, overrides')


def area_interrupts(r,step,far,other):
    p = r.play
    step(22,other)
    step(24,other)
    assert p.peek=='area'
    step(25,far)
    step(27,far)
    assert p.peek=='area' and p.zone=='临河区'
    step(27.1,NEAR)
    assert not p.area_note and p.peek is None and not r.guide.goal
    step(27.3,far)
    assert not p.peek
    for i,attr in enumerate(('chest','lock','wall','scene','last_event')):
        start=30+4*i
        pose=other if i%2==0 else far
        step(start,pose)
        step(start+1.5,pose)
        assert p.peek=='area'
        with patch.object(r.tracker,attr,object()):
            step(start+1.6,pose)
            assert not p.peek and not p.area_note and r.guide.level==0
    with patch.object(r.pad,'chests',False):
        step(52,far)
        step(54,far)
        assert p.peek=='area' and not r.boxes
        tasks=p.area_progress[1]
        assert r.guide.body.tobytes()==Island(1).area_body(None,tasks).tobytes()
        r.notice,r.reward_until='奖励已记',57
        step(54.1,far)
        assert not p.area_note and not p.peek and r.guide._head_args[1]=='奖励已记'
        step(57.1,far)
        assert not p.peek
    step(58,other)
    step(60,other)
    assert p.peek=='area'
    p.execute('view',*p.targets(),60.1,'键鼠')
    assert not p.peek and not p.area_note and p.mode=='仅箭头'
    p.mode,r.reward_until='精简',0.
    print('PASS measured approach, chest, lock, puzzle, task, reward, hidden chests and manual hotkey')


def area_priority(r,step,far,other):
    p,hud = r.play,r.guide
    with patch.object(r.plan,'pinned',TARGET):
        step(62,far)
        step(63.5,far)
        assert p.peek=='area' and r.boxes[0][1]==TARGET
        # 读横幅时位置已刷新，路线列表还保留着上一帧的远距离。
        with patch.object(r,'fix',NEAR):
            assert p.scene_distance(TARGET)<=16<r.boxes[0][0]
            hud.guard_banner()
            assert not p.peek and not hud.body and not hud.goal
        step(64,other)
        step(65.5,other)
        assert p.peek=='area'
        p.execute('detail',*p.targets(),65.5)
        assert p.peek=='detail' and hud.content[0]=='detail' and not p.area_note
        p.collapse()
        step(66,far)
        step(67.5,far)
        assert p.peek=='area'
        quest=QIDS['ER0801']
        with patch.object(r.book,'tracked',return_value=quest),patch.object(r.tracker,'current',quest):
            r.update_guide()
            assert p.peek=='quest' and hud.content[0]=='quest' and not p.area_note
        p.collapse()
    print('PASS fresh position before reroute, manual guide and tracked task take precedence')


def area_stats(r):
    plan=r.plan
    for index in range(len(r.areas)):
        surface={n for n,s in plan.spots.items() if s.area==index and not s.underground}
        boxes=surface & plan.chests
        tasks=surface - boxes
        done=set(sorted(plan.spots)[::3])
        with patch.object(r,'done',list(done)),patch.object(r,'inferred',list(surface-done)):
            assert r.play.area_counts(index)==((len(boxes & done),len(boxes)),(len(tasks & done),len(tasks)))
    print('PASS surface totals for all districts, hidden, inferred and underground excluded from confirmed counts')


def region_and_help(r):
    r.live=True
    r.status='已定位'
    play=r.play
    play.focus(42)
    r.frame_rect=(0,0,1600,1000)
    with patch('time.monotonic') as clock,patch.object(r.guide,'show') as show:
        def step(t,pose):
            clock.return_value=t
            r.fix=pose
            play.expire()
            play.update_area(t)
            r.render()
        step(1,NEAR)
        step(3,NEAR)
        assert play.zone=='临河区' and not play.area_note
        step(4,HOME)
        step(4.6,NEAR)
        assert not play.area_note
        step(7,HOME)
        step(9,HOME)
        assert play.zone=='教堂北区' and not play.area_note and play.peek!='area'
        assert '您已进入' not in show.call_args.args[0] and r.boxes[0][0]<=16
        step(13,HOME)
        assert not play.area_note
        r.pad.region=False
        step(16,NEAR)
        step(18,NEAR)
        assert not play.area_note
        r.pad.region=True
        r.choose(TARGET)
        play.previewed.clear()
        play.peek=None
        step(21,NEAR)
        step(21.6,NEAR)
        assert play.peek=='scene'
        step(28,NEAR)
        step(29,replace(NEAR,x=2088))
        step(42,replace(NEAR,x=2088))
        assert not play.peek
        step(43,replace(NEAR,x=2087,y=504))
        assert play.peek=='detail' and play.help_target==TARGET
        step(51,NEAR)
        step(65,replace(NEAR,y=503))
        assert not play.peek and TARGET in play.helped
        step(67,replace(NEAR,x=2058))
        assert TARGET not in play.helped
        step(68,NEAR)
        step(69,NEAR)
        play.execute('map',TARGET,None,70)
        step(78,NEAR)
        step(94,replace(NEAR,y=503))
        assert not play.peek
        r.under=True
        n = BY_ID['FC1201']
        r.choose(n)
        step(96,HOME)
        key = r.atlas.entry
        entry = ENTRIES[key]
        at = Fix(round(entry['x']),round(entry['y']),0,.74)
        step(97,at)
        step(98,at)
        assert play.peek=='scene' and play.scene_id==n and r.boxes[0][0]>16
        ui=Island(1.2)
        with patch.object(ui,'label',wraps=ui.label) as label:
            assert ui.scene(r)
            assert key in label.call_args_list[0].args[3]
            assert FLOORS[INFO[n]['floor']]['label'] in label.call_args_list[-1].args[3]
        r.status='入口参考'
        play.preview_scene()
        assert not play.peek
        r.under=False
    r.manual(None)
    print('PASS entry photo and floor shown at the entrance only')
    print('PASS area debounce and nearby priority, progress, standing still, one retry and manual override')


def visits(r,g):
    pos=Fix(2080,498,0,.74)
    far=replace(pos,x=2054)
    other=replace(pos,x=2110)
    clear=Image.new('RGB',(262,185))
    glow=clear.copy()
    glow.paste('white',(55,50,61,90))
    r.live=True
    r.plan.pinned=None
    with patch.dict(g,capture=lambda *a,**kw:absent),patch('time.monotonic') as clock:
        def stop(pose,count=6,view=clear,**kwargs):
            r.fix=pose
            image=scene(pose,**kwargs)
            with patch.dict(g,chest_scene=lambda *_:view):
                for i in range(count):
                    clock.return_value+=.16
                    r.observe(image,focus=42)
        clock.return_value=100
        for view in (None,glow):
            r.observer=Observer(r.city,r.points)
            stop(pos,view=view)
            stop(far,2)
            stop(other)
            assert not r.inferred
        for pose,kw in [(replace(pos,score=.51),{}),(pos,{'cover':True}),(pos,{'icon':TARGET,'offset':(2,0)})]:
            r.observer=Observer(r.city,r.points)
            stop(pose,**kw)
            stop(far,2)
            stop(other)
            assert not r.inferred
        r.observer=Observer(r.city,r.points)
        stop(cluster)
        assert not r.observer.away
        stop(pos,3)
        stop(far,2)
        stop(pos)
        assert not r.inferred and r.observer.away.get(TARGET) is False
        clock.return_value+=1
        stop(pos)
        assert not r.inferred
        stop(far,2)
        stop(other)
        assert r.inferred==[TARGET] and not r.done
        stop(other,icon=TARGET,offset=(-1,1))
        assert not r.inferred and TARGET in r.observer.recovered
        clock.return_value+=6
        stop(pos,14)
        assert not r.inferred and not r.done
        assert '离开后再次看清空地' in r.diagnostics.path.read_text('utf8')
    print('PASS two distinct visits, short pass, glare, covered, neighbors, icon return and no re-hide')


if __name__=='__main__':
    r,g,tmp=create()
    try:
        routes(r)
        area_stats(r)
        area_welcome(r)
        region_and_help(r)
        visits(r,g)
        g['capture'].assert_not_called()
        assert not g['SAVE'].exists()
    finally:
        r.root.destroy()
        tmp.cleanup()
