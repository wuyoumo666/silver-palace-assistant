"""金融区同点电网 PG1003 和精工箱 FC1013 的回归测试。"""
import json
from types import SimpleNamespace
from unittest.mock import patch
from test_close_chests import scene, replay, still, absent, prompt
from preview_ui import create
from locator import Fix
from atlas_data import BY_ID,export_progress,load_progress
from observations import Observer
from PIL import Image

box,grid=BY_ID['FC1013'],BY_ID['PG1003']
poses=[Fix(1248,1691,288,.66),Fix(1248,1692,122,.62),Fix(1245,1692,121,.66)]
for pos in poses:
    assert not replay(still(pos)*2)
    assert not replay(still(pos,cover=True)*2)
    assert not replay(still(pos,prompt))
print('PASS three observed positions including blocked minimap, long stop and visible prompt')

r,g,temp=create()
def click(x,y):
    assert r.ui.hit(x,y),(x,y)
    r.press(SimpleNamespace(x=x*r.scale,y=y*r.scale))
def labels():
    return [r.cv.itemcget(i,'text') for i in r.cv.find_all() if r.cv.type(i)=='text']
def first():
    return r.boxes[0][1]
try:
    assert r.plan.grid_near[box]==grid
    assert len(set(r.plan.grid_near.values()))==len(r.plan.grid_near)
    click(310,30)
    assert r.ui.expanded and '更多设置' in labels()
    click(275,255)
    assert '离线地图' in labels()
    click(490,320)
    assert not r.ui.page and not r.live
    r.manual(poses[0])
    r.render()
    assert first()==box and '标记电网已关' in labels() and '宝箱已开' in labels()
    click(532,292)
    assert r.done==[grid] and first()==box and '电网已关 · 宝箱待开' in labels()
    r.plan.selected.add('解谜')
    r.render()
    assert grid not in [row[1] for row in r.boxes]
    click(207,354)
    assert r.done==[grid,box]
    click(214,482)
    assert r.done==[grid] and box in r.keep and first()==box
    assert json.loads(r.keep_path.read_text())==[box]
    assert json.loads(g['SAVE'].read_text())==[grid]
    pack=g['SAVE'].with_name('pair.json')
    export_progress(pack,r.done)
    assert load_progress(pack)==([grid],set(),0)
    print('PASS distinct grid and chest controls, undo, Gucia export and positioning')
    r.save([103045,110139],True)
    click(231,21)
    assert '找回 FC0305' in labels()
    click(266,238)
    assert r.inferred==[103045] and r.keep=={box,110139}
    click(54,28)
    r.manual(poses[1])
    r.render()
    g['capture'].assert_not_called()
    frame=scene(poses[1])
    r.observer=Observer(r.city,r.points)
    with patch.object(r.observer,'update',return_value=[103045,box,110139]):
        g['capture']=lambda *a,**kw:absent
        r.observe(frame)
        assert r.inferred==[103045]
    r.render()
    assert first()==box
    print('PASS recover one suspected chest, reject repeat inference and preserve unrelated records')
    no=Image.new('RGB',(42,395))
    yes=Image.open('work/reward_sample/11770_110107_0_r.png')
    with patch('time.monotonic') as ts:
        for t,pr,rw in [(80,prompt,no),(80.1,absent,no),(80.4,absent,yes)]:
            ts.return_value=t
            g['capture']=lambda *args,**kw:rw if kw else pr
            r.observe(frame)
    assert r.done==[grid,box] and r.inferred==[103045]
    print('PASS restored chest remains eligible for prompt with matched reward')
finally:
    r.root.destroy()
    temp.cleanup()
