"""用模拟游戏窗口、实际 Windows 文字识别和真实控制器检查完整读帧路径。"""
import time,json
from types import SimpleNamespace
from unittest.mock import patch
from preview_ui import create
from test_task_reader import sample
from locator import Fix
from atlas_data import BY_ID
from quests import QIDS
from task_reader import Reader

r,g,tmp=create()
n=QIDS['ER0801']
focus=42
pose=Fix(1248,1691,288,.66)
frames=[['市民差事  开箱快乐','观察四份快递包裹'],[],['声望 ×200']]
def parts(cover,include_safe=False):
    sizes=[(528,360),(760,380),(340,474),(325,218)]
    return [sample(size,lines) for size,lines in zip(sizes,frames+([[]] if include_safe else []))]

def wait_for(fn):
    deadline=time.monotonic()+8
    while not fn():
        assert time.monotonic()<deadline
        r.read_tasks(42)
        assert not r.reader.failed
        time.sleep(.02)

try:
    r.pad.ocr='Windows'
    r.ui.chests()
    r.hud=False
    r.live=True
    r.fix=pose
    r.status='已定位'
    g['gui']=SimpleNamespace(GetForegroundWindow=lambda:focus)
    g['task_regions']=parts
    wait_for(lambda:r.tracker.current==n)
    r.render()
    assert r.tracker.step==2 and not r.done
    print('PASS real OCR subprocess, repeated English-free Chinese goal in background reader')
    frames[:]=[[],['任务完成','开箱快乐'],['声望 ×200']]
    # 识别有时会在两次轮询之间完成。确认已提交这一帧，在消费它之前切走。
    wait_for(lambda:r.reader.busy or not r.reader.results.empty())
    assert not r.done
    focus=0
    r.scan_session+=1
    while r.reader.busy:time.sleep(.02)
    r.read_tasks(42)
    assert not r.done and not r.reader.busy
    focus=42
    wait_for(lambda:n in r.done)
    assert r.done==[n] and r.history[0][1]=='完成提示和奖励'
    print('PASS discards old result on lost focus, named task confirmed with reward')
    frames[:]=[[],['故障电网已关闭'],[]]
    with patch.object(r,'record_event',wraps=r.record_event) as event:
        wait_for(lambda:event.called)
        event.assert_called_once_with(BY_ID['PG1003'],'完成提示两帧')
    r.render()
    assert r.done==[n] and len(r.history)==1 and r.atlas.target==BY_ID['FC1013']
    r.pad.chests=False
    wait_for(lambda:len(r.done)==2)
    assert r.done[-1]==BY_ID['PG1003'] and not r.plan.pinned
    r.pad.chests=True
    assert g['capture'].call_count==0
    proc=r.reader.proc
    r.manual(None)
    proc.wait(timeout=3)
    assert not r.reader and not r.live
    assert set(f.name for f in g['SAVE'].parent.iterdir())=={'progress.json','auto_records.json','recognition.log'}
    log = r.diagnostics.path.read_text('utf8')
    assert 'ER0801' in log and 'PG1003' in log and '已记' in log
    assert '开箱快乐' not in log and '故障电网' not in log and '声望' not in log
    print('PASS two OCR frames, paired grid recorded only with chests off, clean shutdown, no images logged')
    r.ui.chests()
    r.live=True
    s=next(s for s in r.plan.spots.values() if s.name=='墙壁上的游戏' and not s.underground)
    r.fix=Fix(round(s.x),round(s.y),0,.8)
    r.render()
    assert r.atlas.guide and r.plan.spots[r.atlas.guide]==s
    assert r.atlas.expanded and not r.plan.pinned
    r.atlas.toggle()
    r.render()
    assert not r.atlas.expanded
    print('PASS walk near a wall puzzle in chest mode without stealing pin, user dismissal honored')
finally:
    r.root.destroy()
    tmp.cleanup()
