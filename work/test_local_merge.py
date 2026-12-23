"""本地增量验收。使用实际地图、临时进度和隐藏窗口，不读游戏画面。"""
from collections import Counter
from pathlib import Path
import json
import math
from PIL import Image
from preview_ui import create
from atlas_data import BY_ID, INFO, EXTRA, SUPPLEMENT, export_progress, load_progress, picture_path
from locator import BASE, Fix
from desk import GROUPS


def inventory(plan):
    old = json.loads((BASE/'gucia.json').read_text('utf8'))
    assert all(INFO[int(n)]['id']==v['id'] for n,v in old['points'].items())
    assert len(SUPPLEMENT['add'])==220 and len(SUPPLEMENT['omit'])==26
    assert not set(SUPPLEMENT['omit']).intersection(plan.spots)
    assert not EXTRA and len(INFO)==len(BY_ID)==1629 and INFO.keys()<=plan.spots.keys()
    assert len(plan.spots)==4265 and len(plan.categories)==34
    assert set(plan.categories)<={c for group in GROUPS.values() for c in group}
    private = Counter(s.category for n,s in plan.spots.items() if n not in INFO)
    assert private=={'木箱':1033,'食物':1073,'纵向水道':182,'液银':166,'花束':90,
                     '悬赏':46,'地标':19,'重启水道':18,'环流水道':9}
    assert sum(s.underground for n,s in plan.spots.items() if n not in INFO)==93
    assert [k for k,n in BY_ID.items() if INFO[n].get('ambiguous')]==['SF0503']
    assert len(plan.locks)==32 and len(plan.grids)>0
    assert len({k for k in INFO if k>0})==352
    print('PASS 4265 spots, 34 categories, old IDs, floor and duplicate guards')


def routes(plan):
    poses = [(2081,490),(2065,752),(1270,1711),(1378,532),(1248,1691),(1173,1557),(2093,1125)]
    for category in plan.categories:
        plan.selected = {category}
        for under in (False,True):
            pool = {n:s for n,s in plan.spots.items() if s.category==category and s.underground==under}
            for x,y in poses:
                plan.route.clear()
                fix = Fix(x,y,0,.9)
                rows = plan.targets(fix,set(),under)
                assert len(plan.route)==min(12,len(pool)) and set(plan.route)<=pool.keys()
                if not pool:
                    assert not rows
                    continue
                assert rows[0][0]==min(math.hypot(s.x-x,s.y-y) for s in pool.values())
                hidden = {rows[0][1]}
                assert not hidden.intersection(row[1] for row in plan.targets(fix,hidden,under))
    print('PASS 476 category, layer and position combinations')


def cards(r):
    r.ui.chests()
    r.manual(Fix(1378,532,0,.85))
    for key in ('EG1201','SZ1201','PP0505','SF1301','SF0206','WG0504','SF0503','PG0303'):
        n = BY_ID[key]
        spot = r.plan.spots[n]
        r.under = spot.underground
        r.plan.selected = {spot.category}
        r.choose(n)
        r.render()
        assert r.atlas.target==n and bool(r.atlas.floor)==spot.underground
        if not r.atlas.expanded:
            r.atlas.toggle()
            r.render()
        assert r.atlas.expanded
        if r.under:
            assert r.atlas.entry
            r.atlas.entry_photo = False
            r.render()
        labels = [r.cv.itemcget(i,'text') for i in r.cv.find_all() if r.cv.type(i)=='text']
        assert '图片未找到' not in labels
        assert key in labels
        if key=='SF0503':
            assert any('请手动标记' in text for text in labels)
        if key=='PG0303':
            assert any('位置示意' in text for text in labels)
    for path in (BASE/'local-points').glob('*.webp'):
        assert path.stem in BY_ID and picture_path(path.stem)==path
        with Image.open(path) as im:
            im.load()
    print('PASS surface cards, underground entries, real photos and missing photo fallback')


def progress(r,g):
    folder = g['SAVE'].parent
    export = folder/'website.json'
    assert export_progress(export,list(r.plan.spots))==1629
    done,other,ignored = load_progress(export)
    assert set(done)==set(INFO) and not other and not ignored
    original = next(n for n in r.plan.spots if n not in INFO)
    added = BY_ID['EG1201']
    r.confirm(original)
    r.confirm(added)
    assert json.loads(g['SAVE'].read_text('utf8'))==[original,added]
    r.restore(added)
    assert r.done==[original]
    r.extra_path.write_text(json.dumps(['EG1201','ER0801']),'utf8')
    second = type(r)(r.root)
    assert set(second.done)=={original,added,BY_ID['ER0801']} and not second.extra
    assert json.loads(g['SAVE'].read_text('utf8'))==[original]
    second.restore(added)
    assert set(second.done)=={original,BY_ID['ER0801']}
    assert json.loads(second.extra_path.read_text('utf8'))==[]
    g['capture'].assert_not_called()
    print('PASS mark, undo, old extras, read-only startup, export and import')


if __name__=='__main__':
    if not SUPPLEMENT:
        print('SKIP 仅在本机合并资料存在时运行')
    else:
        radar,env,tmp = create()
        try:
            inventory(radar.plan)
            routes(radar.plan)
            cards(radar)
            progress(radar,env)
        finally:
            radar.root.destroy()
            tmp.cleanup()
