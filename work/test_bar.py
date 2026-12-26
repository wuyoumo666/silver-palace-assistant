"""悬浮栏的完整入口回放。只使用本地小地图样本及临时进度。"""
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from preview_ui import create
from test_island import memory
from PIL import Image
from gamepad import BUTTONS


def labels(r):
    return [r.cv.itemcget(i,'text') for i in r.cv.find_all() if r.cv.type(i)=='text']


def click(r,x,y):
    assert r.ui.hit(x,y),(x,y,labels(r))
    r.press(SimpleNamespace(x=r.p(x),y=r.p(y)))


def settle(r):
    deadline = time.perf_counter()+1
    while r.slide_job:
        r.root.update()
        assert time.perf_counter()<deadline
        time.sleep(.002)
    expected = r.ui.OPEN if r.ui.expanded else r.ui.BAR
    assert int(r.cv['height'])==r.p(expected)


def drawer(r,g):
    r.root.update_idletasks()
    assert r.ui.floating and not r.ui.expanded and len(r.ui.hits)==4
    assert r.ui.hit(333,30)[4]==r.minimize and r.ui.hit(360,30)[4]==r.request_close
    assert not any(key in vars(r) for key in ('locator','city','observer','streets'))
    assert not r.tick_job and not r.live and not r.guide.surface
    print('PASS idle memory MiB',memory()[0])
    with patch.object(g['messagebox'],'askyesno',return_value=False) as confirm:
        click(r,218,27)
        confirm.assert_called_once()
    assert not r.live and not r.tick_job
    click(r,315,30)
    settle(r)
    assert '离线地图' not in labels(r) and '任务攻略' not in labels(r)
    assert {'当前目标','筛选目标','记录与恢复  ›'} <= set(labels(r))
    assert not {'开启后自动定位','宝箱探查、区域名、指引样式与配色',
                '设置手柄、键盘和鼠标','离线地图、任务簿、进度'}.intersection(labels(r))
    assert r.ui.hit(296,210)[4]==r.ui.display
    assert '悬浮窗显示与样式' in labels(r) and '快捷键设置' in labels(r)
    assert '显示区域名' not in labels(r) and '宝箱探查' not in labels(r)
    r.press(SimpleNamespace(x=r.p(60),y=r.p(20)))
    r.drag(SimpleNamespace(x_root=25,y_root=15))
    assert r.origin[1]==0
    r.drag(SimpleNamespace(x_root=650,y_root=140))
    anchor=r.origin
    for _ in range(3):
        click(r,310,32)
        click(r,310,32)
        settle(r)
        assert r.origin==anchor
    click(r,299,304)
    assert r.ui.page=='记录'
    click(r,51,32)
    assert r.ui.expanded and r.ui.floating
    click(r,275,255)
    assert '离线地图' in labels(r) and '柔雾深色' not in labels(r)
    click(r,490,320)
    assert '用截图定位' in labels(r)
    click(r,45,28)
    click(r,275,255)
    assert '离线任务簿  ›' in labels(r)
    click(r,344,320)
    assert r.book.tab and not r.ui.page
    click(r,48,22)
    click(r,326,98)
    assert r.ui.page=='筛选'
    click(r,84,152)
    click(r,539,166)
    click(r,477,537)
    assert r.ui.floating and r.ui.expanded and len(r.plan.selected)==7
    r.escape(None)
    settle(r)
    assert not r.ui.expanded
    g['capture'].assert_not_called()
    print('PASS consent, drag, repeated folding, records, map, task book, filters')


def replay(r,g):
    image=Image.open('work/live.png')
    assert image.size==(192,192)
    blank=Image.new('RGB',(192,192))
    screen=SimpleNamespace(GetForegroundWindow=lambda:42,GetClassName=lambda _: 'UnrealWindow',
                           GetWindowText=lambda _: 'SilverPalace',GetClientRect=lambda _: (0,0,1920,1080),
                           ClientToScreen=lambda *_: (0,0))
    def tick(frame):
        r.root.after_cancel(r.tick_job)
        r.next_frame = 0.
        pixels = frame.tobytes() if frame is not None else None
        g['capture'].return_value=frame
        r.tick()
        if pixels is not None and getattr(r,'worker',None):
            deadline = time.monotonic()+3.
            while r.last_frame!=pixels and time.monotonic()<deadline:
                time.sleep(.005)
                if r.tick_job is not None:
                    r.root.after_cancel(r.tick_job)
                r.tick()
    r.pad.keys={key:0 for key in r.pad.keys}
    r.pad.keys['map']=BUTTONS['LB']|BUTTONS['RB']
    with patch.dict(g,capture=Mock(return_value=None),gui=screen), \
            patch.object(g['messagebox'],'askyesno',return_value=True), \
            patch.object(r,'read_tasks'),patch.object(r,'observe'), \
            patch('play.gui.GetForegroundWindow',return_value=42),patch.object(r.guide,'present'):
        click(r,211,29)
        assert r.live and r.ui.floating and '等待游戏' in labels(r)
        assert '停止识别' in labels(r) and not r.ui.expanded
        tick(blank)
        assert r.status=='未匹配' and '定位中' in r.guide.key[0] and not r.cv.find_all()
        tick(image)
        assert r.status=='已定位' and r.boxes and r.guide.key and not r.ui.hits
        assert len(r.plan.selected)==7
        r.play.check(0,1.)
        r.play.check(768,1.02)
        assert r.play.peek=='map' and r.guide.body
        tick(None)
        assert r.status=='已暂停' and r.ui.floating and not r.guide.job
        assert not r.guide.bounds and r.root.attributes('-alpha')==1.
        assert '识别已暂停' in labels(r) and not r.play.peek
        click(r,314,30)
        r.root.after_cancel(r.tick_job)
        settle(r)
        assert 'F8' in labels(r)
        r.pad.desktop = False
        r.render()
        assert 'LB + RB' in labels(r)
        r.pad.desktop = True
        assert '查看定位  ›' in labels(r)
        click(r,74,305)
        assert r.ui.inspecting and '已暂停' in labels(r)
        r.tick_job=r.root.after(5000,r.tick)
        tick(image)
        assert not r.ui.inspecting and r.status=='已定位' and not r.cv.find_all()
        tick(None)
        assert r.ui.floating and not r.ui.expanded
        click(r,227,35)
        assert not r.live and not r.tick_job and not r.play.job and not r.guide.surface
        assert r.ui.floating and '开启识别' in labels(r)
    assert not g['SAVE'].exists() and not r.pad.path.exists()
    print('PASS start, locate, map hotkey, blur, inspect, return and stop')


if __name__=='__main__':
    r,g,tmp=create()
    try:
        drawer(r,g)
        replay(r,g)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
