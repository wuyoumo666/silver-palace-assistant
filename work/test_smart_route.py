"""仅在临时进度中测试路线、跨区、绕行提示和两次看清空地。"""
from dataclasses import replace
from unittest.mock import patch
from PIL import Image
from preview_ui import create
from atlas_data import BY_ID, ENTRIES, INFO, FLOORS
from island import Island
from explore import Planner
from locator import Fix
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
        assert play.zone=='教堂北区' and '任务' in play.area_note and '箱' in play.area_note
        assert play.area_note not in show.call_args.args[0]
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
        region_and_help(r)
        visits(r,g)
        g['capture'].assert_not_called()
        assert not g['SAVE'].exists()
    finally:
        r.root.destroy()
        tmp.cleanup()
