"""教堂南区 SF0102 实测位置和模拟提示。只用临时进度。"""
from dataclasses import replace
from unittest.mock import Mock,patch
from preview_ui import create
from locator import Fix
from task_tracker import Tracker
from atlas_data import BY_ID
from desk import GROUPS
from test_task_reader import sample
from task_reader import Reader
import time

pos=Fix(2093,1125,146,.79)
box=BY_ID['SF0102']
start=[[],[],[],['F  输入密码']]
success=[[],['密码正确'],[],[]]
empty=[[],[],[],[]]


def recognition(spots):
    t=Tracker(spots)
    assert t.near_safe(pos,False) is None and t.near_lock(pos,False)==box
    for dx,dy in [(0,0),(-1,1),(1,-1),(2,0),(0,-2)]:
        f=replace(pos,x=pos.x+dx,y=pos.y+dy)
        t=Tracker(spots)
        assert not t.feed(start,f,False,0,set())
        assert not t.feed(empty,None,False,.6,set())
        assert t.feed(success,None,False,8,set())==(box,'密码箱解锁成功')
        assert not t.feed(success,f,False,8.4,{box})
    other=replace(spots[box],x=2095)
    crowded=Tracker({box:spots[box],42:other})
    assert not crowded.near_lock(pos,False)
    for tt,f,und in [(crowded,pos,False),(Tracker(spots),None,False),(Tracker(spots),pos,True),
                     (Tracker(spots),replace(pos,score=.4),False),(Tracker(spots),replace(pos,x=2101),False)]:
        for i,frame in enumerate([start,success,success]):
            assert not tt.feed(frame,f,und,i*.4,{42})
    for bad in ('密码错误','已取消','解锁失败','密码不正确','未成功'):
        t=Tracker(spots)
        assert not t.feed(start,pos,False,1,set())
        assert not t.feed([[],[bad],[],[]],None,False,1.6,set())
        assert not t.feed(success,pos,False,2,set())
    t=Tracker(spots)
    for i in range(18):
        assert not t.feed(empty,replace(pos,x=2084+i),False,i*.5,set())
    assert not t.feed(success,pos,False,10,set())
    assert not t.feed(start,pos,False,11,set())
    assert not t.feed([[],[],['反应釜晶体 ×10','盎司 ×2000','声望 ×20'],[]],pos,False,12,set())
    assert not t.feed(success,pos,False,102,set())
    for notice in ('密码箱已打开','觅闻锁箱已开启','锁箱开启成功','已解锁密码箱'):
        t=Tracker(spots)
        frame=[[],[notice],[],[]]
        assert not t.feed(frame,pos,False,0,set())
        assert t.feed(frame,pos,False,.5,set())[0]==box
    print('PASS SF0102 offsets, pass-by, occlusion, wrong password, stale or ordinary reward and neighbor')


def controller(r,g):
    r.ui.chests()
    r.plan.selected=set(GROUPS['宝箱与解谜'])
    r.manual(pos)
    r.render()
    assert r.password=='0322' and r.boxes[0][1]==box
    reader=Reader('Windows')
    try:
        limit=time.monotonic()+9
        while reader.busy:
            assert not reader.failed and time.monotonic()<limit
            time.sleep(.02)
        r.reader=reader
        with patch.dict(g,task_regions=Mock(return_value=[])):
            r.read_tasks(42)
            assert g['task_regions'].call_args.args[-1] is True
        for frame,fix,ts in [(start,pos,1),(empty,None,2),(success,None,7)]:
            sizes=[(528,360),(760,380),(340,474),(325,218)]
            reader.submit([sample(size,lines) for size,lines in zip(sizes,frame)],ts)
            lines,_=reader.results.get(timeout=6)
            print('synthetic OCR',lines)
            r.apply_text(lines,fix,False,ts)
        r.render()
        assert not r.password and r.done==[box] and r.history[-1][0]==box
        assert all(row[1]!=box for row in r.boxes)
        r.restore(box)
        r.render()
        assert r.password=='0322' and not r.done and not r.history
        g['capture'].assert_not_called()
        print('PASS Windows OCR, prompt region, hiding after success and recovery')
    finally:
        reader.close()


if __name__=='__main__':
    r,g,tmp=create()
    try:
        recognition(r.plan.spots)
        controller(r,g)
    finally:
        r.root.destroy()
        tmp.cleanup()
