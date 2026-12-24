"""金融区 SF1001 两帧实测坐标，模拟提示全在内存中产生。"""
import json,time
from preview_ui import create
from test_task_reader import sample
from task_reader import Reader
from task_tracker import Tracker
from atlas_data import BY_ID, SUPPLEMENT
from locator import Fix

poses = [Fix(1173,1557,340,.78466),Fix(1174,1556,339,.81068)]
safe = BY_ID['SF1001']
reward = ['反应釜晶体 ×50','盎司 ×1500','声望 ×30']
unlock = ['保险箱已开启']
prompt = ['F  撬锁']
r,g,tmp=create()

def frame(buttons=(),notice=(),loot=()):
    return [[],list(notice),list(loot),list(buttons)]

def validate():
    t=Tracker(r.plan.spots)
    if SUPPLEMENT:
        assert len(t.safes)==34 and len(r.plan.locks)==32
        assert BY_ID['SF1205'] in t.safes and t.safes[BY_ID['SF1205']].underground
        assert r.plan.locks[BY_ID['SF0206']].code=='9527'
        assert r.plan.locks[BY_ID['SF1301']].code=='9742'
    else:
        assert len(t.safes)==35
    for f in poses:
        assert t.near_safe(f,False)==safe
        assert not t.near_safe(f,True)
    assert not t.near_safe(None,False)
    assert not t.near_safe(Fix(1174,1556,0,.49),False)
    for at in range(6):
        assert not t.feed(frame(),poses[at%2],False,at,set())
    for banner in (['保险箱未开启'],['保险箱开启失败'],['开启保险箱'],['撬锁成功']):
        assert not any(t.feed(frame(notice=banner),poses[0],False,k,set()) for k in (7,7.5))
    assert not t.feed(frame(loot=reward),poses[0],False,8,set())
    assert not t.feed(frame(prompt,loot=reward),poses[0],False,8.4,set())
    assert not t.feed(frame(loot=reward),poses[0],False,8.9,set())
    assert not t.feed(frame(prompt),poses[0],False,10,set())
    assert not t.feed(frame(loot=['晶体 ×10','盎司 ×2000','声望 ×20']),poses[0],False,10.5,set())
    assert not t.feed(frame(loot=['反应釜晶体 ×50','盎司 ×15000','声望 ×30']),poses[0],False,11,set())
    assert not t.feed(frame(),None,False,12,set())
    assert not t.feed(frame(notice=['撬锁失败']),None,False,13,set())
    assert not t.feed(frame(loot=reward),poses[0],False,14,set())
    assert not t.feed(frame(prompt),poses[0],False,15,set())
    assert not t.feed(frame(loot=reward),poses[0],False,110,set())
    assert not t.feed(frame(prompt),poses[1],False,111,set())
    assert t.feed(frame(notice=['撬锁成功']),None,False,123,set())[0]==safe
    assert not t.feed(frame(notice=unlock),poses[0],False,125,set())
    assert t.feed(frame(notice=unlock),poses[1],False,125.5,set())[0]==safe
    assert not t.feed(frame(notice=unlock),poses[1],False,126,{safe})
    other=BY_ID['SF0503']
    s=t.safes[other]
    conflict=Fix(s.x,s.y,30,.8)
    assert not t.near_safe(conflict,False)
    assert not any(t.feed(frame(prompt,unlock,reward),conflict,False,k,{other}) for k in (130,130.5))
    standard=BY_ID['SF0706']
    s=t.safes[standard]
    target=Fix(s.x,s.y,0,.75)
    assert not t.feed(frame(['打开保险箱']),target,False,150,set())
    assert t.feed(frame(loot=['反应釜晶体 ×10','盎司 ×2000','声望 ×20']),target,False,151,set())[0]==standard
    print('PASS measured offsets, no pass-by, stale/partial loot, cancellation, timer, occlusion and same-site conflict')

def through_reader():
    reader=Reader('Windows')
    try:
        start=time.monotonic()
        while reader.busy and not reader.failed and time.monotonic()-start<10:time.sleep(.02)
        assert not reader.failed and not reader.busy
        def scan(regions,at,fix):
            sizes = [(528,360),(760,380),(340,474),(325,218)]
            reader.submit([sample(size,lines) for size,lines in zip(sizes,regions)],at)
            seen,t=reader.results.get(timeout=5)
            print('synthetic',seen)
            r.apply_text(seen,fix,False,t)
        r.ui.chests()
        r.plan.selected={'保险箱','解谜'}
        r.manual(poses[0])
        r.render()
        assert r.boxes[0][1]==safe
        scan(frame(prompt),22,poses[0])
        assert not r.done
        scan(frame(),23,None)
        scan(frame(loot=reward),24,Fix(1188,1556,0,.78))
        r.render()
        assert r.done==[safe] and safe not in [row[1] for row in r.boxes]
        assert json.loads(g['SAVE'].read_text())==[safe] and r.history[0][:2]==[safe,'保险箱撬锁奖励']
        r.restore(safe)
        r.render()
        assert not r.done and safe in [row[1] for row in r.boxes] and not r.history
        for at in [25,25.4]:
            r.apply_text(frame(notice=unlock),poses[0],False,at)
        assert not r.done
        print('PASS Windows Chinese OCR, real controller, hidden after moving, recovery and no duplicate write')
    finally:
        reader.close()

try:
    validate()
    through_reader()
    g['capture'].assert_not_called()
finally:
    r.root.destroy()
    tmp.cleanup()
