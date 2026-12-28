"""按实测位置和识别结果回放街头收集，进度只写进独立测试目录。"""
import json
from dataclasses import replace
from queue import Queue
from types import SimpleNamespace
from unittest.mock import Mock, patch
from preview_ui import create
from atlas_data import BY_ID
from locator import Fix
from task_tracker import Tracker

LP,MB = BY_ID['LP0707'],BY_ID['MB0702']
PACKAGE = ['迷失包裹x1']
FIRST = ['反应釜晶体x5','盎司x1000','页谋的纸质书x2','I...','声望x10']
SECOND = ['反应釜晶体x5','盎司x1000','勿研究》入门 x2','勺纸质书签x2','塑产望x10']
P = Fix(1374,1278,0,.71)
M = Fix(1357,1153,0,.48)
POST = Fix(1859,1466,180,.819)


def frame(rewards=(),prompt='',banner=''):
    return (['开箱快乐','与快递员交谈','邮筒','迷失包裹'],[banner],rewards,[prompt])


def replay(spots,pose,frames,done=(),under=False):
    t = Tracker(spots)
    result = []
    for i,f in enumerate(frames):
        hit = t.feed(f,pose,under,10+i*.35,set(done))
        if hit:
            result.append(hit[0])
    return result


def safety(spots):
    empty,paid = frame(),frame(PACKAGE)
    pickup = [empty,frame(['迷失包装x1']),paid,paid]
    post = [empty,empty,frame(FIRST),frame(SECOND)]
    for n,f,series in [(LP,P,pickup),(MB,M,post)]:
        for dx in (-1,0,1):
            assert replay(spots,replace(f,x=f.x+dx),series)==[n]
        for bad in [None,replace(f,score=.35),replace(f,x=f.x+10)]:
            assert not replay(spots,bad,series)
        assert not replay(spots,f,series,{n})
        assert not replay(spots,f,series,under=True)
        assert not replay(spots,f,[empty]*6+[frame(prompt='邮筒'),frame(banner='迷失包裹x1')])
        assert not replay({n:spots[n],42:replace(spots[n],x=f.x+3)},f,series,{42})
        assert not replay(spots,f,series[2:])
        assert not replay(spots,f,series[:2]+[frame(banner='挑战失败')]+series[2:])
        t = Tracker(spots)
        for i,a in enumerate(series[:2]):
            assert not t.feed(a,f,False,10+i*.3,set())
        t.reset()
        assert not any(t.feed(a,f,False,11+i*.3,set()) for i,a in enumerate(series[2:]))
    assert not replay(spots,P,[paid,empty,paid])
    assert replay(spots,P,[empty,frame(['迷 失 包 裹 × 1'])])==[LP]
    win = frame(['反 应 釜 晶 体 × 5','盎 司 × 1000','纸 质 书 签 × 2','声 望 × 1 0'])
    assert replay(spots,M,[empty,empty,win,win])==[MB]
    for row in ['迷失包装x1','迷失包裹x10','交付迷失包裹x1','迷失包裹','迷失包裹×0']:
        assert not replay(spots,P,[empty,frame([row])])
    assert not replay(spots,P,post)
    assert not replay(spots,M,pickup)
    assert not replay(spots,M,post[:-1])
    assert replay(spots,M,[*post[:-1],empty,post[-1]])==[MB]
    assert not replay(spots,M,[*post[:-1],empty,empty,post[-1]])
    assert not replay(spots,M,[*post[:-1],frame(banner='挑战失败'),post[-1]])
    assert not replay(spots,M,post[:-1]+[frame(['盎司x2000','声望x20','物品x2'])])
    assert not replay(spots,M,[empty,empty,frame(SECOND),frame(SECOND)])
    assert not replay(spots,M,[empty,empty,frame([FIRST[0],FIRST[1],FIRST[-1]])]*2)
    twin = {MB:spots[MB],42:replace(spots[MB],category='基础',x=M.x+9)}
    assert not replay(twin,M,post,{42})
    assert not replay(spots,Fix(1471,1060,0,.76),[empty]*8)
    print('PASS pass-by, mixed labels, adjacent and collected points, stale rewards, low confidence, reset')


def cadence(r,g):
    reader = SimpleNamespace(results=Queue(),busy=False,failed=False,close=Mock(),submit=Mock())
    r.reader = reader
    wall = Fix(1871,1622,0,.73)
    with patch.dict(g,gui=SimpleNamespace(GetForegroundWindow=lambda:42),task_regions=Mock(return_value=None)), \
            patch('time.monotonic',return_value=100.) as clock:
        for pose in (P,M,POST,wall,replace(P,x=P.x+1),replace(M,x=M.x-1)):
            r.fix = pose
            r.read_tasks(42)
            assert g['task_regions'].call_args.args[-1] is True
            assert abs(r.next_scan-clock.return_value-.16)<1e-6
            clock.return_value += .17
        r.fix = Fix(1856,1165,4,.654)
        r.read_tasks(42)
        assert r.fast_target==BY_ID['SS0602'] and len(g['task_regions'].call_args.args)==1
        assert abs(r.next_scan-clock.return_value-.16)<1e-6
        clock.return_value += .17
        for pose in (None,replace(M,score=.35),replace(P,score=.48)):
            r.fix = pose
            r.read_tasks(42)
            assert len(g['task_regions'].call_args.args)==1
            assert abs(r.next_scan-clock.return_value-.30)<1e-6
            clock.return_value += .31
        for code in ('MB0303','MB0304','MB0801','MB0305','LP0801','LP0310','LP0309'):
            s = r.plan.spots[BY_ID[code]]
            r.fix = Fix(round(s.x)-1,round(s.y)+1,0,.7)
            r.next_scan = clock.return_value+.28
            r.read_tasks(42)
            assert r.fast_target==BY_ID[code] and abs(r.next_scan-clock.return_value-.16)<1e-6
            clock.return_value += .05
        assert 119<r.reader_until-clock.return_value<=120
    r.stop_reader()
    reader.close.assert_called_once()
    print('PASS 160ms scans at measured mailbox, package and wall offsets, weak or lost location at 300ms')


def mailbox(r,g):
    n = BY_ID['MB1104']
    empty = frame()
    a,b = frame(FIRST),frame(SECOND)
    split = frame(['盎司x1000','声望x10'])
    for dx in (-1,0,1):
        p = replace(POST,x=POST.x+dx)
        assert replay(r.plan.spots,p,[empty,empty,b,split])==[n]
        assert replay(r.plan.spots,p,[empty,empty,frame(FIRST[:1]),a,b])==[n]
        assert not replay(r.plan.spots,p,[empty,empty,b,frame(['声望x20']),split])
    reader = SimpleNamespace(results=Queue(),busy=True,failed=False,close=lambda:None)
    r.reader = reader
    with patch.dict(g,gui=SimpleNamespace(GetForegroundWindow=lambda:42)),patch('time.monotonic') as clock:
        for case in ('stale','session','window','moved','weak','conflict','failed','partial','ok'):
            r.reset_scan()
            r.fix = POST
            for at in (1.,1.3):
                r.apply_text(empty[:3],POST,False,at)
            for i,at in enumerate((1.6,3.55)):
                clock.return_value = at+(2.7 if case=='stale' else 1.85)
                data = b if i or case=='partial' else a
                if i:
                    if case=='moved':
                        r.fix = M
                    if case=='weak':
                        r.fix = replace(POST,score=.31)
                    if case=='conflict':
                        data = frame(['盎司x2000','声望x20','物品x2'])
                    if case=='failed':
                        data = frame(SECOND,banner='挑战失败')
                meta = (at,41 if case=='window' else 42,r.scan_session-int(case=='session'),POST,False,None,False)
                reader.results.put((data[:3],meta))
                r.read_tasks(42)
            assert r.done==([n] if case=='ok' else []),(case,r.done)
    assert len(r.history)==1 and r.history[0][0]==n
    r.restore(n)
    r.stop_reader()
    print('PASS MB1104 delayed OCR, split rewards, stale, session, window, position, partial, conflict and undo')


def delayed_street(spots):
    pose = Fix(2053,1263,0,.67)
    first = ['反应釜品体x5','盗益司x1000','《万物研究》x2','页谋的纸质书 x2','塑声望x10']
    second = ['反应金品体x5','盎司x1000','研究》入门 x2','纸质签x2','塑产望x10']
    for rows in (first,[first[0],'盗益司x2000',*first[2:]]):
        t = Tracker(spots)
        for at in (.6,1.):
            assert not t.feed(frame()[:3],pose,False,at,set())
        assert not t.late_street(frame(rows)[:3],pose,pose,1.53,3.32,set())
        result = t.feed(frame(second,banner='LEVEL 声望值+10 3100/4900')[:3],pose,False,3.52,set())
        assert (result[0] if result else None)==(BY_ID['MB0106'] if rows==first else None)
    for fix,delay,row,expected in [(P,1.85,PACKAGE,LP),(P,2.6,PACKAGE,None),(POST,1.8,PACKAGE,None),
                                   (P,1.8,['迷失包装x1'],None),(None,1.8,PACKAGE,None)]:
        t = Tracker(spots)
        assert not t.feed(frame()[:3],P,False,1.,set())
        result = t.late_street(frame(row)[:3],P,fix,1.5,1.5+delay,set())
        assert (result[0] if result else None)==expected
    print('PASS MB0106 measured typos and delay, conflicting coins, late package and changed position')


def reward_gaps(spots):
    # 实测偏移。遮掉第一个声望增量，迫使合流跨过空栏和两次 8px 外的定位。
    pose = Fix(1921,588,339,.713)
    edge = [Fix(1923,589,336,.753),Fix(1924,589,309,.771),Fix(1925,588,315,.751)]
    back = Fix(1925,587,324,.728)
    t = Tracker(spots)
    n = t.near_street(pose,False)
    assert n and t.street[n].category=='邮筒' and t.near_street(edge[1],False) is None
    def attempt(gap,end=2.02):
        t.reset()
        for at in (.5,.75):
            assert not t.feed(frame(),pose,False,at,set())
        assert not t.feed(frame(FIRST[:2]),pose,False,1.,set())
        for i,p in enumerate(gap):
            assert not t.feed(frame(),p,False,1.26+i*.25,set())
        return t.feed(frame(['声望x10']),back,False,end,set())
    assert attempt(edge)[0]==n
    assert not attempt(edge+[back],2.25)
    assert not attempt([replace(edge[1],x=1930)])
    assert not attempt(edge,4.01)
    print('PASS measured mailbox drift, three empty frames, departure and original timeout')


def package_run(spots):
    for code in ('LP0707','LP1003','LP0110'):
        n = BY_ID[code]
        s = spots[n]
        # LP0110 与 BC0121 平面相距仅 5 像素，按前两次实测的拾取偏移模拟。
        p = Fix(round(s.x)-1,round(s.y)-1,0,.73)
        for case in ('late','moving','gap','neighbor','weak','typo','chest','jump'):
            data = spots if case!='neighbor' else {n:s,42:replace(s,x=p.x+16)}
            t = Tracker(data)
            assert not t.feed(frame()[:3],p,False,10,set())
            for i in range(1,9):
                q = replace(p,x=p.x+i*2)
                if i==4:
                    if case=='weak':
                        q = replace(q,score=.35)
                    if case=='jump':
                        q = replace(q,x=q.x+40)
                    if case=='gap':
                        q = None
                t.record_position(q,10+i*.23)
            rows = ['迷失包装x1'] if case=='typo' else FIRST if case=='chest' else PACKAGE
            if case=='moving':
                hit = t.feed(frame(rows)[:3],q,False,11.84,set())
            else:
                hit = t.late_street(frame(rows)[:3],replace(p,x=p.x+2),q,10.23,11.84,set())
            assert (hit[0] if hit else None)==(n if case in ('late','moving') else None),(code,case,hit)
    print('PASS package run and delayed pickup at LP0707, LP1003, LP0110; rejects jumps, neighbors and chest loot')


def wall(spots):
    n = BY_ID['WG1102']
    pose = Fix(1871,1622,0,.73)
    title = '墙壁上的游戏'
    playing = ([title,'移动小球到指定位置','按住重置'],[],[],[])
    noise = ([title,'●移动小球到指定位置','按住重置'],[],['尚日、10'],[])
    rows = ['反应签品体x10','益司x2000','万物研究》进x2','范的蓝钢签x2','塑产望x20']
    paid = ([title,'按住重置'],['LEVEL','声望值+20','3060/4900'],rows,[])
    for skip in (False,True):
        t = Tracker(spots)
        for at,f,regions in [(13.49,pose,playing),(14.20,pose,playing),
                             (15.30,Fix(1872,1621,0,.71),noise)]:
            assert not t.feed(regions,f,False,at,set())
        if skip:
            data = frame(['反应签品体x10','益司x2000','比》进阶篇x2','B签氯x2','塑产望x20'])
            hit = t.feed(data,Fix(1870,1619,0,.74),False,18.75,set())
        else:
            hit = t.feed(paid,Fix(1869,1620,0,.67),False,16.39,set())
        assert hit and hit[0]==n
    for series in ([paid]*3,[playing,paid],[playing]*5,[playing]*2+[frame()]*5,
                   [playing]*2+[frame(rows[:-1])],[playing]*2+[frame(banner='挑战失败'),paid],
                   [playing]*2+[frame(FIRST)],[playing]*2+[frame(rows,prompt='开启宝箱')]):
        assert not replay(spots,pose,series)
    complete = [playing,playing,paid]
    for category in ('精工','保险箱','邮筒','解谜'):
        assert not replay({n:spots[n],42:replace(spots[n],category=category,x=1876)},pose,complete,{42})
    assert not replay(spots,replace(pose,score=.45),complete)
    assert not replay(spots,pose,complete,{n})
    assert not replay(spots,pose,complete,under=True)
    print('PASS WG1102 measured goal and rewards, dropped first frame, no pass-by, cancel, partial or neighbor')


def save_and_restore(r,g):
    for t,x,y,score,rows in [(36.32,1377,1280,.75,[]),
                             (38.84,1375,1278,.73,['迷失包装x1']),(40.14,1374,1278,.76,PACKAGE),
                             (115.41,1356,1152,.50,[]),(116.42,1356,1153,.50,[]),
                             (118.08,1357,1156,.46,[]),(120.69,1356,1153,.47,['11']),
                             (121.83,1357,1153,.48,[]),(122.92,1357,1153,.48,FIRST),
                             (124.42,1357,1153,.52,SECOND)]:
        r.apply_text(frame(rows)[:3],Fix(x,y,0,score),False,t)
    assert r.done==[LP,MB] and [row[0] for row in r.history]==r.done, r.done
    assert json.loads(g['SAVE'].read_text('utf8'))==r.done and not r.inferred
    r.restore(LP)
    r.apply_text(frame(PACKAGE),P,False,125)
    assert r.done==[MB]
    r.restore(MB)
    assert not r.done and not r.history
    r.apply_text(frame(['心'])[:3],Fix(1387,1558,0,.77),False,275.07)
    r.apply_text(frame(['迷失包裹x1','公'])[:3],Fix(1386,1557,0,.79),False,276.66)
    assert r.done==[BY_ID['LP1003']]
    print('PASS measured LP0707, LP1003 and MB0702 rewards, independent progress, history and undo')


def street_scene(spots):
    title = (['寻找旧时光','寻找失主','0重现街景'],[],[])
    maid = (['寻找失主','0重现街景'],['完美主义的女仆'],[])
    # 实机右侧晶体、书签与顶部声望增量分帧出现，未读到「街景已复原」。
    first = ([],[],[r'0反应釜品体\10',r'万物研究\2'])
    book = ([],['3292/5225'],['0反应釜品体','盎司','万物研究0x2','诡的蓝钢书x2'])
    rep = (['寻找失主'],['声望值礻20'],['0反应釜品体','盎司','x2',r'啲蓝钢书签\2'])
    money = ([],[],['0反应釜品体','盎司','x2000','书签x2'])
    series = [title,maid,first,book,rep]
    count = 0
    for n,s in spots.items():
        if s.name!='重现街景':
            continue
        pose = Fix(round(s.x)+1,round(s.y)-1,0,.71)
        assert replay(spots,pose,series+[money])==[n],n
        assert replay(spots,pose,[title,maid,first,book,money])==[n],n
        count += 1
    n = BY_ID['SS0602']
    # 完成后另获一次小地图授权，实测 SS0602 相对标注点偏移 (+1,+3)。
    pose = Fix(1856,1165,4,.6538127064704895)
    assert replay(spots,pose,series)==[n]
    chest = spots[BY_ID['LC0601']]
    assert not replay(spots,Fix(round(chest.x),round(chest.y),4,.71),series)
    for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
        assert replay(spots,replace(pose,x=pose.x+dx,y=pose.y+dy),series)==[n]
    t = Tracker(spots)
    for at,part in ((17.13,title),(17.42,maid),(23.71,([],[],['了〕盎司'])),(23.86,first),
                    (24.23,book),(24.62,([],['声望值00','3300/5225'],book[2])),(25.11,rep)):
        event = t.feed(part,pose,False,at,set())
        assert (event[0] if event else None)==(n if at==25.11 else None)
    for invalid in (series[1:],series[2:],[title,maid,book,book],[title,maid,first,first],
                    [title,maid,frame(banner='挑战失败'),first,book,rep],
                    [title,maid,frame(prompt='开启宝箱'),first,book,rep],
                    [title,maid,first,book,frame(['盎司x4000']),rep],
                    [title,maid,first,book,frame(['盎司x2']),rep],
                    [title,maid,first,book,([],['声望值+40'],[])],
                    [title,maid,first,book,([],['声望值20/5225'],[])],
                    [title,maid]+[(title[0],b,c) for _,b,c in series[2:]]+[frame(),frame()],
                    [title,maid]+[frame()]*21+series[2:]):
        assert not replay(spots,pose,invalid)
    for bad in (None,replace(pose,score=.48),replace(pose,x=pose.x+16)):
        assert not replay(spots,bad,series)
    assert not replay(spots,pose,series,{n})
    assert not replay(spots,pose,series,under=True)
    t = Tracker(spots)
    for i,f in enumerate(series):
        if i==2:
            t.record_position(Fix(round(chest.x),round(chest.y),4,.71),10.5)
        assert not t.feed(f,pose,False,10+i*.35,set())
    for cat in ('精工','保险箱','解谜','邮筒'):
        assert not replay({n:spots[n],42:replace(spots[n],category=cat,x=1859)},pose,series,{42})
    print('PASS real street-scene split rewards at',count,'map points, no title-only, pass-by, stale or conflicting confirmation')


def puzzle_banners(spots):
    # 合成文案覆盖正反语序。不能把这些句子当成实机采集记录。
    examples = {
        '重现街景':('街景已复原','街景已重现','已复原街景','街景复原成功','重现街景完成'),
        '关闭故障电网':('故障电网已关闭','故障电网关闭成功'),
        '校准故障灯具':('故障灯具已校准','故障灯具校准成功'),
        '重启极锥':('极锥已重启','已重启极锥','极锥重启成功'),
        '古迹修复':('古迹已修复','已修复古迹','古迹修复完成'),
    }
    tracker = Tracker(spots)
    count = 0
    for name,lines in examples.items():
        for n in tracker.names[name]:
            s = spots[n]
            pose = Fix(round(s.x)+1,round(s.y)-1,0,.7)
            for text in lines:
                assert tracker.identify([text],pose,s.underground)==n,(n,text)
                assert not tracker.identify([text],None,s.underground)
                assert not tracker.identify([text],replace(pose,score=.4),s.underground)
            count += 1
        one = {n:s}
        result = frame(banner=lines[-1])
        assert replay(one,pose,[result,result],under=s.underground)==[n]
        assert not replay(one,pose,[result],under=s.underground)
        assert not replay(one,pose,[result,result],{n},s.underground)
        assert not replay(one,pose,[result,result],under=not s.underground)
        assert not replay({n:s,42:replace(s,x=s.x+3)},pose,[result,result],{42},s.underground)
        for label in (name,name+'失败',name+'未完成',name+'已完成 0/1','目标更新'+name,'请'+name):
            assert not tracker.identify([label],pose,s.underground)
        task = ([name,lines[-1]],[],FIRST,[])
        assert not replay(one,pose,[task,task,frame(FIRST)],under=s.underground)
    print('PASS synthetic completion banners at',count,'puzzle points, weak/adjacent/covered/task-only guards')


def puzzle_fade(spots):
    p = Fix(1228,474,18,.605)
    weak = replace(p,score=.57)
    loot = [r'反应釜品体\10','盎司x2000','万物研究x2','蓝钢书签x2']
    t = Tracker(spots)
    n = t.near_puzzle('重现街景',p,False)
    assert n
    def attempt(title,drift):
        t.reset()
        frames = [(p,label,[]) for label in title]+[(weak,'',loot)]*drift
        frames += [(p,label,loot) for label in ('重现街','现街景','普通任务','普通任务')]
        hits = []
        for i,(fix,label,rows) in enumerate(frames):
            result = t.feed(([label],[],rows),fix,False,10+i*.22,set())
            if result:
                assert i==len(frames)-1
                hits.append(result[0])
        return hits
    assert attempt(['0重现街','0现街景'],2)==[n]
    assert not attempt(['重现街景']*2,3)
    for label in ('前往重现街景','重现街景失败','重现街景任务','重现'):
        assert not attempt([label]*2,0)
    print('PASS truncated puzzle titles, brief weak fixes, reward overlap and unrelated task text')


if __name__=='__main__':
    r,g,tmp = create()
    try:
        safety(r.plan.spots)
        cadence(r,g)
        mailbox(r,g)
        delayed_street(r.plan.spots)
        reward_gaps(r.plan.spots)
        package_run(r.plan.spots)
        wall(r.plan.spots)
        puzzle_banners(r.plan.spots)
        puzzle_fade(r.plan.spots)
        street_scene(r.plan.spots)
        save_and_restore(r,g)
    finally:
        r.root.destroy()
        tmp.cleanup()
