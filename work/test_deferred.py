"""按实测偏移构造移动小地图，所有状态和进度只写测试目录。"""
import json
from dataclasses import replace
from unittest.mock import patch
from preview_ui import create
from test_bar import click, labels
from test_close_chests import scene, absent, prompt
from atlas_data import BY_ID, export_progress, load_progress
from locator import Fix, nearby

BOX = BY_ID['FC0406']
OTHER = BY_ID['BC0415']
NEAR = Fix(2294,325,0,.76)
PASS = [replace(NEAR,x=2281,y=y) for y in range(317,333,3)]
APPROACH = [replace(NEAR,x=x,y=y) for x,y in [(2278,320),(2278,321),(2279,322),(2280,323),(2281,324)]]


def walk(r,clock,path=PASS,interval=.15,**kwargs):
    for pose in path:
        clock.return_value += interval
        r.fix = pose
        r.observe(scene(pose,**kwargs))


def navigation(r,g,clock):
    r.fix = APPROACH[0]
    r.render()
    first,second = r.plan.route[:2]
    assert first==BOX
    walk(r,clock,APPROACH[:3])
    assert not r.deferred
    walk(r,clock,APPROACH[3:4])
    r.render()
    assert r.plan.route[0]==second and BOX not in r.plan.route
    assert r.boxes[0][1]==second and r.notice=='未见图标，已先跳过'
    assert json.loads(r.deferred_path.read_text())==[BOX]
    assert not r.done and not r.inferred and not r.history
    assert not g['SAVE'].exists() and not g['AUTO'].exists()
    dest = g['SAVE'].with_name('export.json')
    r.save([OTHER])
    export_progress(dest,r.done,r.extra)
    assert load_progress(dest)==([OTHER],set(),0) and r.deferred=={BOX}
    _,_,dx,dy,*_ = next(row for row in nearby(r.fix,r.points,set(),False) if row[1]==BOX)
    click(r,*r.view.project(dx,dy))
    assert r.plan.pinned==BOX and r.boxes[0][1]==BOX and not r.deferred
    assert json.loads(r.deferred_path.read_text())==[]
    walk(r,clock)
    assert not r.deferred
    print('PASS approach, immediate next stop, notification, map click, pin, no progress or export changes')


def silent(r,g,clock):
    r.plan.selected = {'基础'}
    r.fix = PASS[0]
    r.render()
    head = r.boxes[0][1]
    assert head!=BOX
    walk(r,clock)
    r.render()
    assert r.deferred=={BOX} and not r.notice and r.boxes[0][1]==head
    r.plan.selected.add('精工')
    r.render()
    assert BOX not in r.plan.route and r.deferred=={BOX}
    plan = r.plan
    plan.selected = {'精工'}
    hidden = set(plan.spots)-{BOX}
    assert plan.targets(r.fix,hidden,False)[0][1]==BOX and plan.route==[BOX]
    assert plan.targets(r.fix,set(),False)[0][1]!=BOX
    other = BY_ID['FC0304']
    plan.deferred.add(other)
    assert plan.targets(r.fix,hidden-{other},False,BOX)[0][1]==other
    plan.deferred.remove(other)
    walk(r,clock,PASS[-1:],icon=BOX,offset=(2,0))
    assert not r.deferred and json.loads(r.deferred_path.read_text())==[]
    walk(r,clock)
    assert not r.deferred
    clock.return_value+=5
    walk(r,clock)
    assert r.deferred=={BOX}
    with patch.dict(g,capture=lambda *a,**kw:absent if kw else prompt):
        r.fix = NEAR
        r.observe(scene(NEAR),stationary=True)
    assert not r.deferred and not r.done
    log = r.diagnostics.path.read_text('utf8')
    assert '延后：路过' in log and '恢复延后：再次看到' in log
    print('PASS silent pass, filter change, automatic return, offset icon, four-second grace and interaction')


def guards(r,g,clock):
    for path,options in [(PASS[:3],{}),(PASS,{'interval':.8}),(PASS[:4],{'interval':.08}),
                         (PASS,{'cover':True}),(PASS,{'icon':BOX,'offset':(-2,0)}),
                         ([replace(p,score=.64) for p in PASS],{}),([PASS[0]]*8,{}),
                         ([replace(p,x=2274) for p in PASS],{}),
                         ([Fix(2056,y,0,.76) for y in range(746,762,3)],{}),
                         ([Fix(1234,y,0,.76) for y in range(1685,1701,3)],{})]:
        r.reset_scan()
        clock.return_value+=5
        walk(r,clock,path,**options)
        assert not r.deferred,(path,r.deferred)
    for guard in (r.keep,r.observer.recovered):
        guard.add(BOX)
        walk(r,clock)
        assert not r.deferred
        guard.remove(BOX)
    r.tracker.remember((BOX,),clock.return_value,[],prompt=True)
    walk(r,clock)
    assert not r.deferred
    r.reset_scan()
    r.tracker.chest = (OTHER,),clock.return_value
    walk(r,clock)
    assert not r.deferred
    # 连续两帧被遮挡必须打断清空；单帧弱定位或偶发单帧遮挡可容忍继续累计。
    r.reset_scan()
    walk(r,clock,PASS[:3])
    walk(r,clock,PASS[3:5],cover=True)
    walk(r,clock,PASS[3:6])
    assert not r.deferred
    r.reset_scan()
    walk(r,clock,PASS[:2])
    walk(r,clock,[replace(PASS[2],score=.60)])
    walk(r,clock,PASS[3:5])
    assert r.deferred=={BOX}
    r.clear_deferred()
    r.reset_scan()
    walk(r,clock,PASS[:2])
    walk(r,clock,PASS[2:3],cover=True)
    walk(r,clock,PASS[3:5])
    assert r.deferred=={BOX}
    r.clear_deferred()
    r.reset_scan()
    walk(r,clock,PASS[:3])
    walk(r,clock,[replace(PASS[3],x=2308)])
    walk(r,clock,PASS[3:6])
    assert not r.deferred and not g['SAVE'].exists() and not g['AUTO'].exists()
    print('PASS timing, static, weak fix, single-frame jitter, two-frame cover, icon, outer ring, cluster, mechanism, keep, recall, busy and jump')


def bridge(r,g,clock):
    # FC0809 实测转弯路径。不同坐标共六处，但直线位移始终不足四个地图单位。
    box = BY_ID['FC0809']
    turn = [Fix(x,y,252,.72) for x,y in [(1519,1020),(1518,1020),(1517,1020),
                                         (1517,1021),(1517,1022),(1517,1023)]]
    approach = [Fix(x,1021,93,.68) for x in range(1526,1520,-1)]
    r.fix = turn[0]
    r.render()
    assert r.boxes[0][1]==box
    for path in (turn,approach):
        for kwargs in ({'icon':box,'offset':(-2,0)},{'icon':box,'offset':(2,0)},{'cover':True}):
            r.reset_scan()
            clock.return_value+=5
            walk(r,clock,path,**kwargs)
            assert not r.deferred
        r.reset_scan()
        clock.return_value+=5
        walk(r,clock,path)
        r.render()
        assert r.deferred=={box} and box not in r.plan.route
        assert not g['SAVE'].exists() and not g['AUTO'].exists()
        r.clear_deferred()
    r.reset_scan()
    walk(r,clock,turn[:3]*4)
    assert not r.deferred
    r.reset_scan()
    for pose in turn:
        walk(r,clock,[pose,replace(pose,angle=pose.angle+1)],interval=.28)
    assert r.deferred=={box} and not r.done and not r.inferred
    r.clear_deferred()
    r.reset_scan()
    walk(r,clock,[approach[0]]*12)
    assert not r.deferred and not r.inferred
    print('PASS FC0809 measured turn, slow steps, approach, repeated positions, cover and offset icons')


def persistence(r,g,clock):
    walk(r,clock)
    assert r.deferred=={BOX}
    r.apply_text([[],[],[],['开启宝箱']],NEAR,False,clock.return_value)
    assert not r.deferred and not r.done
    r.reset_scan()
    clock.return_value+=5
    walk(r,clock)
    assert r.deferred=={BOX}
    r.confirm(BOX)
    assert not r.deferred and r.done==[BOX]
    r.save([BY_ID['BC0004']],True)
    r.keep_path.write_text(json.dumps([OTHER]))
    remaining = BY_ID['FC0304']
    saved = [BOX,OTHER,remaining,BY_ID['BC0004'],BY_ID['FC1013'],9999999]
    r.deferred_path.write_text(json.dumps(saved))
    fresh = type(r)(r.root)
    assert fresh.deferred=={remaining} and json.loads(r.deferred_path.read_text())==[remaining]
    fresh.ui.records('自动')
    fresh.render()
    assert '清空延后（1）' in labels(fresh)
    click(fresh,185,550)
    assert not fresh.deferred and json.loads(r.deferred_path.read_text())==[]
    assert fresh.done==[BOX] and fresh.inferred==[BY_ID['BC0004']]
    print('PASS OCR release, confirmed removal, restart cleanup, clear button and independent progress')


if __name__=='__main__':
    for check in (navigation,silent,guards,bridge,persistence):
        radar,env,tmp=create()
        try:
            radar.ui.chests()
            radar.live=True
            radar.status='已定位'
            with patch('time.monotonic',return_value=30.) as clock:
                check(radar,env,clock)
            env['capture'].assert_not_called()
        finally:
            radar.root.destroy()
            tmp.cleanup()
