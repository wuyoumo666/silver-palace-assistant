"""用地图真实配对检查路线、自动记账、独立撤销及 Gucia 往返。只写临时存档。"""
import json
from unittest.mock import Mock, patch

from preview_ui import create
from atlas_data import BY_ID, export_progress, load_progress
from locator import Fix
from task_tracker import PUZZLE_RESULTS
from web_panel import build_map_data


def map_ids(r) -> set[int]:
    return {p['id'] for under in (False,True) for p in build_map_data(r,under)['points']}


def routes(r):
    p = r.plan
    r.ui.chests()
    r.live,r.hud,r.pad.chests = True,False,True
    p.selected = {'解谜','精工'}
    assert len(p.rewards)==len(p.mechanisms)==47
    assert sum(m in p.grids for m in p.rewards)==33
    assert sum(p.spots[b].underground for b in p.mechanisms)==1
    puzzles = {n for n,s in p.spots.items() if s.category=='解谜'}
    visible = map_ids(r)
    assert visible & puzzles==puzzles-p.rewards.keys() and p.mechanisms.keys()<=visible
    for m,b in p.rewards.items():
        s = p.spots[b]
        r.fix,r.under = Fix(s.x,s.y,0,.75),s.underground
        p.route.clear()
        r.render()
        assert b in p.route and not set(p.route).intersection(p.rewards)
        assert b in [row[1] for row in r.boxes] and m not in [row[1] for row in r.boxes]
        assert r.atlas.target==b and r.atlas.guide==m
        if s.underground:
            r.atlas.change_guide(None)
            r.render()
            pins = {n for _,_,n in r.atlas.pins}
            assert b in pins and m not in pins
            assert any(r.cv.itemcget(i,'text')=='图解步骤' for i in r.cv.find_all() if r.cv.type(i)=='text')
    r.choose(m)
    r.render()
    assert p.route[0]==m and m in map_ids(r)
    p.pinned = None
    r.pad.chests = False
    r.render()
    assert m in p.route and b not in p.route and puzzles<=map_ids(r)
    r.pad.chests = True
    p.selected = {'解谜'}
    r.render()
    assert m in p.route and map_ids(r)==puzzles
    print('PASS 47 paired routes and Web markers, pinned, puzzles only, chests off, standalone',len(puzzles)-47)


def banner(r,n: int,at: float):
    s = r.plan.spots[n]
    pose = Fix(round(s.x)+1,round(s.y)-1,0,.7)
    rows = [[],[PUZZLE_RESULTS[s.name][0]],[],[]]
    for ts in (at,at+.35):
        r.apply_text(rows,pose,s.underground,ts)


def events(r,g):
    r.under = False
    r.fix = Fix(1248,1691,288,.66)
    grid,box = BY_ID['PG1003'],BY_ID['FC1013']
    for i,m in enumerate(r.plan.rewards):
        banner(r,m,10+i)
    assert not r.done and not r.history and not g['SAVE'].exists() and not r.can_defer(box)
    with patch.object(r,'save',wraps=r.save) as save:
        r.apply_text([[],[],[],['开启宝箱']],r.fix,False,60)
        r.apply_text([[],[],['反应釜晶体x10','盎司x2000','声望x20'],[]],r.fix,False,60.3)
        save.assert_called_once()
    assert r.done==[grid,box]==json.loads(g['SAVE'].read_text('utf8'))
    assert [row[0] for row in r.history]==[box] and r.linked=={grid}
    dest = g['SAVE'].with_name('export.json')
    assert export_progress(dest,r.done)==2 and load_progress(dest)==([grid,box],set(),0)
    r.reload_profile_state()
    r.restore_chest(box)
    assert not r.done and not r.history and not r.linked
    r.confirm(box)
    assert r.done==[grid,box] and not r.history
    r.ui.undo()
    assert not r.done
    r.pad.chests = False
    banner(r,grid,65)
    assert r.done==[grid] and r.history[0][0]==grid
    r.pad.chests = True
    r.confirm(box,'开箱奖励')
    r.reload_profile_state()
    r.restore_chest(box)
    assert r.done==[grid] and [row[0] for row in r.history]==[grid]
    print('PASS 47 paired banners silent, one chest save, one history row, Gucia both, linked vs separate undo')
    for i,key in enumerate(('PG0303','PR1202','PR1203','SS0201','CL0504','RR0004')):
        banner(r,BY_ID[key],70+i)
        assert r.done[-1]==BY_ID[key] and r.history[-1][0]==BY_ID[key]
    print('PASS unpaired grids and cones, independent scenes, lamps and ruins')


def migration(r,g):
    r.save([])
    boxes = list(r.plan.mechanisms)
    original = [BY_ID['BC0905'],*boxes]
    path = g['SAVE']
    path.write_text(json.dumps(original),'utf8')
    history = r.history_path.read_bytes()
    r.reload_profile_state()
    assert r.done[-len(original):]==original and r.linked==set(r.plan.rewards)
    assert len(r.done)==len(original)+47 and json.loads(path.read_text('utf8'))==r.done
    assert any(json.loads(f.read_text('utf8'))==original for f in r.backup_dir.glob('*.json'))
    assert r.history_path.read_bytes()==history and not r.history
    with patch.dict(g,_atomic_write=Mock(side_effect=AssertionError('repeat write'))):
        r.load_quests()
    r.save([])
    src = path.with_name('import.json')
    export_progress(src,boxes)
    with patch.object(g['filedialog'],'askopenfilename',return_value=str(src)), \
            patch.object(g['messagebox'],'askyesno',return_value=True):
        r.transfer(True)
    assert len(r.done)==94 and not r.history and r.linked==set(r.plan.rewards)
    assert set(r.done)==set(boxes)|r.linked
    r.create_profile('独立档')
    assert not r.done and not r.linked
    r.switch_profile('主号')
    assert len(r.done)==94 and r.linked==set(r.plan.rewards)
    print('PASS startup backup, repeat load, Gucia import 47 -> 94, history untouched, profile isolation')


if __name__=='__main__':
    r,g,tmp = create()
    try:
        routes(r)
        events(r,g)
        migration(r,g)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
