"""用实测移动偏移和底图复核地表固定图标。只写 preview_ui 的临时存档。"""
import json
import math
from dataclasses import replace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw
from preview_ui import create
from test_bar import click, labels
from test_close_chests import scene
from atlas_data import INFO
from explore import CHESTS, Spot
from locator import Fix, RADIUS
from task_tracker import ChestWatch, ExitWatch, SafeExit
from web_panel import build_state, perform_action

CATEGORIES = ('邮筒','包裹','节庆箱','保险箱','密码箱','解谜')
# 现场前四帧相对包裹的偏移、朝向、定位分数和距首帧秒数。
OFFSETS = [(-10,10.5,327,.71,0.),(-9,14.5,331,.76,.26),(-5,17.5,344,.77,.51),(-1,17.5,350,.73,.78)]


def sample_ids(r) -> dict[str,int]:
    spots = {n:s for n,s in r.plan.spots.items() if not s.underground and s.category in (*CHESTS,*CATEGORIES)}
    assert r.pass_spots==spots and len(r.plan.rewards)==47
    assert not set(spots).difference(r.chest_ids).intersection(r.observer.tiers)
    samples = {}
    for n,s in spots.items():
        if s.category not in CATEGORIES or n in r.plan.rewards or INFO.get(n,{}).get('ambiguous'):
            continue
        if all(math.hypot(s.x-p.x,s.y-p.y)>50 for k,p in spots.items() if k!=n):
            samples.setdefault(s.name if s.category=='解谜' else s.category,n)
    samples['解谜'] = samples['墙壁上的游戏']
    return samples


def path(s: Spot) -> list[Fix]:
    return [Fix(round(s.x+x),round(s.y+y),a,score) for x,y,a,score,_ in OFFSETS]


def walk(r,clock,poses: list[Fix],*,times=None,icon: Spot | None=None,still: bool=False) -> None:
    start = clock.return_value+.16
    for i,f in enumerate(poses):
        clock.return_value = start+(times[i] if times else i*.16)
        r.fix = f
        frame = scene(f)
        if icon:
            dx,dy = icon.x-f.x,icon.y-f.y
            a = math.radians(f.angle)
            x = round(95.5+(dx*math.cos(a)-dy*math.sin(a))*80/RADIUS)+2
            y = round(95.5+(dx*math.sin(a)+dy*math.cos(a))*80/RADIUS)-1
            ImageDraw.Draw(frame).polygon([(x,y-8),(x+7,y),(x,y+8),(x-7,y)],'white','black',2)
        r.track_chests(frame,42,stationary=still)


def surface(r,g,clock,ids):
    with patch.object(r.observer,'watch_prompt',side_effect=AssertionError('unexpected prompt')):
        for cat in CATEGORIES:
            n = ids[cat]
            s = r.plan.spots[n]
            poses = path(s)
            r.reset_scan()
            r.plan.selected = {cat}
            walk(r,clock,poses[:3])
            assert len(r.observer.pass_clear[n].positions)==3 and not r.deferred
            walk(r,clock,poses[3:],icon=s)
            assert n not in r.observer.pass_clear and not r.deferred
            walk(r,clock,poses,icon=s)
            assert n not in r.observer.pass_clear and not r.deferred
            r.reset_scan()
            walk(r,clock,poses,times=[row[-1] for row in OFFSETS])
            assert r.deferred=={n} and json.loads(r.deferred_path.read_text())==[n],cat
            walk(r,clock,poses,icon=s)
            assert r.deferred=={n}  # 通用画面差异无法确认图标身份，等明确的交互证据。
            walk(r,clock,[replace(poses[-1],angle=i) for i in range(12)])
            assert n not in r.observer.empty and not r.observer.visit and n not in r.observer.settled
            assert not r.done and not r.inferred and not r.history and not r.observer.candidates
            assert not g['SAVE'].exists() and not g['AUTO'].exists()
            r.clear_deferred()
    print('PASS six surface categories, rotated field offsets, one icon interrupts, no prompt, inference or progress')


def thresholds(r,g,clock,ids):
    n = ids['邮筒']
    s = r.plan.spots[n]
    r.plan.selected = {s.category}
    f = path(s)[0]
    for shift in (-14,14):
        frame = scene(f).point(lambda x:x+shift)
        # 同为 10px，水平方向扣除箭头后只剩 185 个像素，斜向才够原门槛 188。
        for x,y,state in [(7.92,5.94,'unknown'),(10,0,'unknown'),(8,6,'clear'),(12.5,0,'clear'),
                          (19.5,0,'approach'),(26,0,'approach'),(26.1,0,'unknown')]:
            assert r.observer.classify(frame,f,x,y,chest=False)==state,(shift,x,y)
    poses = [Fix(round(s.x)-d,round(s.y),33,.65) for d in (21,20,19,18)]
    for seq,times in [(poses,[0,.15,.3,.439]),(poses,[0,.15,.3,1.051]),
                      ([replace(p,x=p.x-5) for p in poses],None),
                      ([poses[0],poses[1],poses[2],replace(poses[1],y=poses[1].y+1)],None),
                      ([poses[0],poses[1],poses[2],poses[0],poses[1]],None),
                      ([*poses[:2],replace(poses[1],score=.49),*poses[2:]],None),
                      ([*poses[:2],replace(poses[1],x=poses[1].x+13),*poses[2:]],None)]:
        r.reset_scan()
        walk(r,clock,seq,times=times)
        assert not r.deferred,(seq,times)
    for score in (.5,.649):
        r.reset_scan()
        walk(r,clock,poses[:2])
        weak = replace(poses[2],score=score)
        walk(r,clock,[weak])
        e = r.observer.pass_clear[n]
        assert e.misses==1 and len(e.positions)==2
        walk(r,clock,[weak])
        assert n not in r.observer.pass_clear
        walk(r,clock,[*poses[:2],weak,*poses[2:]])
        assert r.deferred=={n}
        r.clear_deferred()
    for seq in (poses,poses[::-1]):
        r.reset_scan()
        walk(r,clock,seq,times=[0,.15,.3,.44])
        assert r.deferred=={n}
        r.clear_deferred()
    r.reset_scan()
    walk(r,clock,poses[:2])
    hidden = replace(poses[1],x=round(s.x)-27)
    walk(r,clock,[hidden,hidden])
    assert n not in r.observer.pass_clear
    print('PASS score, 4 distinct positions, 0.44s, displacement, inner ring, jump, weak frame and timeout')


def exclusions(r,g,clock,ids):
    plan = r.plan
    for n,s in plan.spots.items():
        if s.underground or s.category not in (*CHESTS,*CATEGORIES) or INFO.get(n,{}).get('ambiguous'):
            assert not r.can_defer(n),s
    assert all(not r.can_defer(n) and not r.can_defer(box) for n,box in plan.rewards.items())
    r.pad.chests = False
    plan.selected = {'解谜'}
    for n,s in r.pass_spots.items():
        if s.category!='解谜' or n in plan.rewards:
            continue
        others = set(r.pass_near(s.x,s.y,12))-{n}
        if len(others)==1 and plan.spots[next(iter(others))].category=='包裹':
            break
    else:
        raise AssertionError('missing puzzle and parcel neighbors')
    r.reset_scan()
    walk(r,clock,path(s))
    assert not r.deferred and n not in r.observer.pass_clear
    r.done = list(others)
    walk(r,clock,path(s))
    assert r.deferred=={n}
    r.clear_deferred()
    r.done = []
    for cat in CATEGORIES:
        n = ids[cat]
        poses = path(plan.spots[n])
        plan.selected = {cat}
        r.reset_scan()
        walk(r,clock,poses)
        assert (n in r.deferred)==(n not in plan.chests),cat
        r.clear_deferred()
    r.pad.chests = True
    n = ids['邮筒']
    poses = path(plan.spots[n])
    plan.selected = {'邮筒'}
    r.reset_scan()
    with patch.dict(g,HAS_TEMPLATES=False),patch.object(r,'observe',side_effect=AssertionError('chest scan')):
        walk(r,clock,poses)
    assert r.deferred=={n}
    r.clear_deferred()
    for live,under,selected,still in [(False,False,True,False),(True,True,True,False),
                                      (True,False,False,False),(True,False,True,True)]:
        r.live,r.under = live,under
        plan.selected = {'邮筒'} if selected else {'食物'}
        r.reset_scan()
        walk(r,clock,poses,still=still)
        assert not r.deferred and not r.observer.pass_clear
    print('PASS map whitelist, 47 pairs, ambiguous, underground, unselected neighbor, switches and stationary')


def interactions(r,g,clock,ids):
    t = r.tracker
    n = ids['邮筒']
    poses = path(r.plan.spots[n])
    r.plan.selected = {'邮筒'}
    box = next(iter(t.chests))
    at = clock.return_value+1
    for obj,field,value in [(t,'lock',(ids['密码箱'],at)),(t,'chest',((box,),at)),
                            (t,'watch',ChestWatch((box,),at,at,started=at)),
                            (t,'code_exit',ExitWatch(ids['密码箱'],at)),(t,'safe_exit',SafeExit(ids['保险箱'],at)),
                            (t,'last_loot',None),(r.observer,'awaiting_reward',Mock(return_value=True))]:
        r.reset_scan()
        walk(r,clock,poses[:3])
        with patch.object(obj,field,value if value is not None else clock.return_value),patch.object(r,'check_reward'):
            walk(r,clock,poses[3:])
        assert n not in r.observer.pass_clear and not r.deferred,field
    for cat,watch in [('邮筒','street_watch'),('包裹','street_watch'),('节庆箱','festival_watch'),
                      ('保险箱','lock'),('密码箱','lock'),('解谜','wall'),('校准故障灯具','scene')]:
        n = ids[cat]
        s = r.plan.spots[n]
        r.plan.selected = {s.category}
        r.reset_scan()
        walk(r,clock,path(s))
        assert r.deferred=={n}
        title = [s.name,'移动小球到指定位置'] if watch=='wall' else [s.name] if watch=='scene' else []
        action = ['撬锁' if cat=='保险箱' else '输入密码'] if watch=='lock' else []
        f = Fix(round(s.x),round(s.y),0,.75)
        clock.return_value += .16
        r.apply_text([title,[],[],action],f,False,clock.return_value)
        assert getattr(t,watch) and not r.deferred and json.loads(r.deferred_path.read_text())==[],cat
        walk(r,clock,path(s))
        assert n not in r.observer.pass_clear and not r.deferred and not r.done and not r.inferred
    r.reset_scan()
    n = ids['校准故障灯具']
    s = r.plan.spots[n]
    f = Fix(round(s.x),round(s.y),0,.75)
    r.deferred.update({n,ids['邮筒']})
    r.apply_text([[],['故障灯具已校准'],[],[]],f,False,clock.return_value)
    assert t.last_event and r.deferred=={ids['邮筒']} and not r.done
    r.clear_deferred()
    r.reset_scan()
    print('PASS global interaction guards, OCR locks, street, festival, wall and scene restore only their targets')


def navigation(r,g,clock,ids):
    n = ids['包裹']
    s = r.plan.spots[n]
    r.plan.selected = {s.category}
    r.fix = path(s)[0]
    r.reward_until = 0
    r.render()
    assert r.plan.route[0]==n
    walk(r,clock,path(s))
    r.render()
    assert r.notice=='未见图标，已先跳过' and n not in r.plan.route and r.boxes[0][1]!=n
    click(r,*r.view.project(*r.pass_offset(n)))
    assert r.plan.pinned==n and r.plan.route[0]==n and not r.deferred
    walk(r,clock,path(s))
    assert not r.deferred
    r.plan.pinned = None
    r.plan.route = [next(k for k,p in r.plan.spots.items() if p.category==s.category and k!=n)]
    r.reward_until = 0
    walk(r,clock,path(s))
    assert r.notice=='顺路跳过空位 '+INFO[n]['id']
    r.clear_deferred()
    print('PASS first stop and nearby HUD, projected map click, pin and no repeat defer')


def shared_frame(r,g,clock,ids):
    r.plan.selected = set(CATEGORIES)
    r.reset_scan()
    for n,s in r.pass_spots.items():
        if s.category not in CATEGORIES:
            continue
        f = Fix(round(s.x)-16,round(s.y),127,.74)
        near = r.pass_near(f.x,f.y,26)
        boxes = near.keys() & r.chest_ids
        other = {k for k in near.keys()-boxes if r.can_defer(k) and
                 len(r.pass_near(r.pass_spots[k].x,r.pass_spots[k].y,12))==1}
        if boxes and len(other)>=2 and min(near.values())>=11:
            break
    else:
        raise AssertionError('missing mixed frame')
    r.fix = f
    frame = scene(f)
    with patch.object(Image.Image,'rotate',autospec=True,side_effect=Image.Image.rotate) as rotate:
        r.observe(frame)
        assert rotate.call_count==1
    assert other<=r.observer.pass_clear.keys() and boxes & r.observer.clear_tiles.keys()
    assert not other.intersection(r.observer.clear_tiles) and not other.intersection(r.observer.empty)
    print('PASS one rotation for a shared frame with',len(boxes),'chest(s) and',len(other),'other sources')


def persistence(r,g,clock,ids):
    selected = {ids[c] for c in CATEGORIES}
    invalid = {n for n,s in r.plan.spots.items() if s.underground or s.category not in (*CHESTS,*CATEGORIES)
               or INFO.get(n,{}).get('ambiguous') or n in r.plan.rewards}
    r.deferred_path.write_text(json.dumps(sorted(selected|invalid)),'utf8')
    fresh = type(r)(r.root)
    assert fresh.deferred==selected and set(json.loads(r.deferred_path.read_text()))==selected
    fresh.create_profile('路过测试')
    assert not fresh.deferred
    fresh.switch_profile('主号')
    assert fresh.deferred==selected and fresh.deferred is fresh.plan.deferred
    state = build_state(fresh)
    assert state['deferred_count']==6 and {row['num'] for row in state['records']['延后']}==selected
    for n in selected:
        s = fresh.plan.spots[n]
        fresh.plan.selected = {s.category}
        f = path(s)[0]
        assert n not in {row[1] for row in fresh.plan.targets(f,set(),False)}
        assert fresh.plan.targets(f,set(fresh.plan.spots)-{n},False)[0][1]==n
    perform_action(fresh,'restore_item',{'num':ids['邮筒'],'kind':'延后'})
    assert fresh.deferred==selected-{ids['邮筒']}
    perform_action(fresh,'clear_deferred',{})
    assert not fresh.deferred and not build_state(fresh)['deferred_count']
    fresh.deferred.update(selected)
    fresh.confirm(ids['保险箱'])
    assert fresh.deferred==selected-{ids['保险箱']}
    fresh.ui.records('自动')
    fresh.render()
    assert '清空延后（5）' in labels(fresh)
    click(fresh,185,550)
    assert not fresh.deferred and json.loads(fresh.deferred_path.read_text())==[]
    assert fresh.done==[ids['保险箱']] and not g['AUTO'].exists()
    print('PASS restart cleanup, real profile switch, six return routes, Web and classic count, restore, clear and done')


if __name__=='__main__':
    r,g,tmp = create()
    try:
        r.ui.chests()
        r.live = True
        r.status = '已定位'
        ids = sample_ids(r)
        with patch('time.monotonic',return_value=30.) as clock, \
                patch.dict(g,chest_scene=Mock(side_effect=AssertionError('scene capture'))):
            for check in (surface,thresholds,exclusions,interactions,navigation,shared_frame,persistence):
                check(r,g,clock,ids)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
