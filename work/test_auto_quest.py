"""模拟游戏任务栏，验证攻略跟随任务而不改动路线和进度。"""
import time
from unittest.mock import patch
from preview_ui import create
from test_bar import click, labels
from locator import Fix
from quests import QIDS, QUESTS
from atlas_data import BY_ID

r,g,tmp = create()
errand,story = QIDS['ER0801'],QIDS['AT0601']
chest = BY_ID['FC1013']
pose = Fix(1248,1691,288,.66)


def read(*lines, count=2):
    for _ in range(count):
        r.apply_text((lines,[],[]),r.fix,False,time.monotonic())
        r.render()


def select_tasks():
    r.ui.expanded = True
    r.render()
    click(r,315,100)
    click(r,80,266)
    assert '自动跟随游戏任务栏' in labels(r)
    for x,kind in ((300,'差事'),(470,'轶闻')):
        if kind not in r.ui.draft:
            click(r,x,222)
    click(r,477,537)
    assert {'差事','轶闻'} <= r.plan.selected
    r.live,r.status,r.fix = True,'已定位',pose
    r.frame_rect = (0,0,1920,1080)
    r.play.focus(42)
    r.choose(chest)
    r.render()
    assert r.boxes[0][1]==chest and r.play.mode=='精简'


def follow():
    goal = ('市民差事·开箱快乐','观察四份快递包裹')
    selected = r.plan.selected.copy()
    read(goal[0])
    assert r.play.peek=='quest' and r.tracker.step is None
    r.play.until = 0
    r.play.expire()
    read(*goal,count=1)
    assert r.play.peek!='quest'
    read(*goal,count=1)
    assert r.play.peek=='quest' and r.guide.body and r.guide.content[0]=='quest'
    assert '开箱快乐' in r.guide.key[0] and '第 3 步' in r.guide.key[0]
    assert r.play.targets()[0] is None and r.book.log.step(errand)==0
    deadline = r.play.until
    read(*goal)
    assert r.play.until==deadline
    r.play.until = 0
    r.play.expire()
    read(*goal)
    assert not r.play.peek
    for mode in ('quest',None):
        r.play.execute('detail',*r.play.targets(),time.monotonic())
        assert r.play.peek==mode
    r.play.execute('map',*r.play.targets(),time.monotonic())
    read('轶闻·画家之死',count=1)
    assert not r.book.tracked()
    read('轶闻·画家之死',count=1)
    assert r.play.peek=='map' and r.guide.content[0]=='map'
    r.fix,r.status = None,'未匹配'
    r.play.execute('map',*r.play.targets(),time.monotonic())
    r.render()
    assert r.book.tracked()==story and r.play.peek=='quest' and not r.boxes
    assert '任务步骤' in r.guide.key[0] and r.tracker.step is None
    read('开箱快乐  画家之死')
    assert not r.book.tracked() and not r.play.peek
    read('差事 画家之死')
    assert not r.book.tracked() and not r.play.peek
    r.plan.selected.remove('轶闻')
    read('轶闻 画家之死')
    assert not r.play.peek and not r.book.tracked()
    r.plan.selected.add('轶闻')
    r.play.mode = '仅箭头'
    read('轶闻 画家之死')
    assert not r.play.peek
    r.fix,r.status,r.play.mode = pose,'已定位','完整面板'
    r.render()
    assert r.book.auto and r.book.current==story and '追踪中' in labels(r)
    assert '任务攻略' not in labels(r)
    r.book.close()
    read('轶闻 画家之死')
    assert not r.book.tab
    read(*goal)
    assert r.book.auto and r.book.current==errand and '画面识别 · 第 3 步' in labels(r)
    r.apply_text(([],['任务完成','开箱快乐'],['声望 ×200']),pose,False,time.monotonic())
    r.render()
    assert r.done==[errand] and not r.book.tab
    assert r.plan.pinned==chest and selected==r.plan.selected
    r.play.focus(None)
    g['capture'].assert_not_called()
    print('PASS filters, stable OCR, timeout, guide hotkey, switching, ambiguity, completion and pin')


try:
    for n,q in QUESTS.items():
        if q['kind'] in ('差事','轶闻'):
            for _ in range(2):
                r.tracker.tracking([q['kind']+q['title']],time.monotonic(),set())
            assert r.tracker.current==n,q['title']
    r.tracker.tracking([],time.monotonic()+6,set())
    with patch('guide.gui.GetForegroundWindow',return_value=42),patch.object(r.guide,'present'):
        select_tasks()
        follow()
finally:
    r.root.destroy()
    tmp.cleanup()
