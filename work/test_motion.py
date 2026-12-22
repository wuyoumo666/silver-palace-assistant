"""只在屏幕外运行助手画布，检查切页中途的点击、反向和落位。"""
import _tkinter
import time
from types import SimpleNamespace

import win32api
from preview_ui import create
from test_bar import click


def settle(r):
    deadline = time.perf_counter()+1.5
    frames = set()
    while r.motion.job:
        frames.add(r.motion.job)
        # update() 在高分屏下会一次执行多帧。逐个取事件，按计时器编号去重。
        if not r.root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT):
            time.sleep(.001)
        assert time.perf_counter()<deadline
    assert r.motion.shade is None and not r.cv.find_withtag('veil')
    assert not r.cv.find_withtag('incoming') and not r.motion.dx and not r.motion.dy
    assert not r.motion.offset and len(frames)>=3
    # 动画之后按钮、图片和文字必须与静态重画完全对齐。
    def layout():
        return [(r.cv.type(i),r.cv.coords(i)) for i in r.cv.find_all()]
    before=layout()
    r.render()
    assert before==layout()
    return len(frames)


def check(r,scale):
    r.manual_scale=scale
    r.ui.return_bar()
    r.ui.expanded=True
    r.ui.switch_input('手柄')
    r.render()
    r.root.update()
    click(r,88,201)
    assert r.ui.page=='显示' and r.motion.job
    settle(r)
    r.escape(None)
    settle(r)
    click(r,90,258)
    assert r.motion.job and r.motion.dy>0
    assert r.motion.local(r.p(50),r.p(30))==(r.p(50)/scale,r.p(30)/scale)
    # 特意点第一行下缘。若没换算动画偏移，这里会改到下一行。
    r.press(SimpleNamespace(x=r.p(400),y=r.p(168)+r.motion.dy))
    assert r.pad.edit=='map' and not r.motion.job
    r.escape(None)
    click(r,136,99)
    assert r.motion.job and r.motion.shift<0
    start=time.perf_counter()
    while time.perf_counter()-start<.05:
        r.root.update()
        time.sleep(.002)
    x=r.cv.coords('thumb')[0]
    click(r,57,99)
    assert abs(r.cv.coords('thumb')[0]-x)<2
    frames=[settle(r)]
    for i in range(10):
        click(r,136 if i%2==0 else 57,99)
    frames.append(settle(r))
    r.escape(None)
    frames.append(settle(r))
    r.ui.navigate('ok')
    assert r.ui.page=='筛选'
    frames.append(settle(r))
    click(r,100,215)
    assert r.motion.job and r.ui.group=='采集材料'
    frames.append(settle(r))
    r.escape(None)
    click(r,271,255)
    settle(r)
    click(r,344,320)
    frames.append(settle(r))
    click(r,450,62)
    assert r.book.tab=='分区'
    frames.append(settle(r))
    click(r,559,66)
    assert r.book.tab=='进度'
    frames.append(settle(r))
    r.escape(None)
    click(r,306,305)
    frames.append(settle(r))
    click(r,200,93)
    assert r.ui.record_kind=='其他'
    frames.append(settle(r))
    r.escape(None)
    assert r.motion.job
    r.play.focus(42)
    assert r.motion.job is None and r.motion.shade is None
    r.play.focus(None)
    print('PASS scale',scale,'animation ticks',frames)


if __name__=='__main__':
    r,g,tmp=create()
    errors=[]
    try:
        left=win32api.GetSystemMetrics(76)+win32api.GetSystemMetrics(78)+100
        r.position=lambda w,h:r.root.geometry(f'+{left}+10')
        r.root.report_callback_exception=lambda *args:errors.append(args)
        r.render()
        g['show_desktop'](r.root)
        for scale in (1.,1.35,2.):
            check(r,scale)
        assert not errors,errors
        g['capture'].assert_not_called()
        assert not r.done and not r.pad.path.exists()
        print('PASS mid-slide clicks, reversals, menu navigation, static layout and cleanup')
    finally:
        r.root.destroy()
        tmp.cleanup()
