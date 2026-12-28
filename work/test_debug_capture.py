"""用临时目录、已存的实录和内存里的按键事件验证现场采集，不读屏。"""
import json
from pathlib import Path
import time
from unittest.mock import patch
from PIL import Image
import win32security as security
from preview_ui import create
from atlas_data import BY_ID
from hotkeys import F6
from task_reader import Reader
from task_tracker import Recall
from test_chest_ocr import BOX, POSE, LOOT
from test_hotkey_queue import raw
from test_task_reader import sample
from web_panel import build_state, perform_action


def wait_until(check):
    end = time.perf_counter()+10
    while not check():
        assert time.perf_counter()<end, 'timeout'
        time.sleep(.005)


def saved(r, count):
    debug = r.debug_capture
    wait_until(lambda: not debug.finished.empty())
    r.root.after_cancel(r.debug_job)
    r.poll_debug_capture()
    assert debug.status=='已保存现场',debug.status
    paths = sorted(debug.directory.glob('*/summary.json'))
    assert len(paths)==count,paths
    return paths[-1].parent,json.loads(paths[-1].read_text('utf8'))


def inherited(folder: Path) -> None:
    for path in (folder,folder/'summary.json',next(folder.glob('*.png'))):
        info = security.GetNamedSecurityInfo(str(path),security.SE_FILE_OBJECT,security.DACL_SECURITY_INFORMATION)
        acl = info.GetSecurityDescriptorDacl()
        assert acl.GetAceCount() and all(acl.GetAce(i)[0][1] & security.INHERITED_ACE
                                        for i in range(acl.GetAceCount())),path.name


def collect(r,g,engine):
    r.fix,r.fast_target = POSE,BOX
    prompt = sample((325,218),['开启宝箱'])
    parts = [None,None,sample((340,474),LOOT),prompt]
    strip = Image.open('work/reward_sample/11770_110107_0_r.png').convert('RGB')
    r.reader = rd = Reader(engine)
    try:
        wait_until(lambda: not rd.busy or rd.failed)
        assert rd.engine==engine and not rd.failed,rd.engine
        with patch.dict(g,game=lambda:(42,1920,1080,1.),chest_scene=lambda *_:None), \
                patch.object(g['gui'],'GetForegroundWindow',return_value=42), \
                patch.dict(g,task_regions=lambda *a,**kw:parts),patch.dict(g,capture=lambda **kw:strip):
            for _ in range(2):
                wait_until(lambda: not rd.busy)
                r.scan_regions(42,time.monotonic(),False,None,(BOX,))
                lines,_ = rd.results.get(timeout=8)
                trace = r.debug_capture.frames[-1].ocr
                assert trace['engine']==engine and trace['lines']==lines and trace['status']=='done'
            assert trace['cached']==[2,3]
            first = r.debug_capture.frames[-2]
            assert first.ocr['raw'][2] and first.ocr['raw'][3]
            assert first.images['strip'] is strip and first.images['interaction'] is prompt
        # 单独验证纠错前后的差别，避免把最终结果复制两份冒充原文。
        wrong = '原始测试行' if engine=='Windows' else '开启定箱'
        reread = (patch('task_reader.read_lines',side_effect=[[wrong],['开启宝箱']]) if engine=='Windows'
                  else patch('offline_ocr.OfflineOCR.decode',return_value=wrong))
        wait_until(lambda: not rd.busy)
        rd.clear_cache()
        trace = {}
        with reread:
            rd.submit([None,None,None,prompt],0,trace)
            lines,_ = rd.results.get(timeout=8)
        assert wrong in trace['raw'][3] and '开启宝箱' in lines[3] and wrong not in lines[3]
    finally:
        r.stop_reader()
    print('PASS',engine,'original lines, final rows, cached regions, reuse of existing images')


def hotkey(r,g):
    debug,k = r.debug_capture,r.play.keys
    r.observer.arm(BOX,time.monotonic())
    wide = Image.new('RGB',(86,475),(17,25,40))
    with patch.dict(g,capture=lambda **kw:wide):
        r.check_reward(True)
    assert debug.wide[-1].images['strip_wide'] is wide and not debug.directory.exists()
    r.play.hwnd = 42
    kb = r.pad.bindings['键盘']
    with patch('hotkeys.down',return_value=False),patch('hotkeys.watch_buttons',return_value=True), \
            patch.object(k,'register'),patch.object(k,'ensure_window'), \
            patch('hotkeys.gui.GetForegroundWindow',return_value=42):
        k.poll(False,False)
        assert F6 not in k.keyboard_extra
        with patch.dict(kb,view=F6),patch.object(r.play,'execute') as action:
            k.poll(True,False)
            raw(k,F6)
            raw(k,F6,True)
            k.poll(True,False)
            assert action.call_args.args[0]=='view' and not debug.directory.exists()
        k.last_action_by_vk.clear()
        k.poll(True,False)
        raw(k,F6)
        raw(k,F6)
        raw(k,F6,True)
        assert len(k.action_pulses)==1
        k.poll(True,False)
        assert r.notice!='已保存现场'
        folder,data = saved(r,1)
        inherited(folder)
        assert r.notice=='已保存现场' and r.reward_active()
        with patch.object(r.guide,'show') as show:
            r.update_guide()
            assert show.call_args.args[0]=='已保存现场'
        k.poll(False,False)
    assert data['trigger']=='F6' and data['point']=='FC0304' and data['logs']
    first,cached = data['frames'][-2:]
    assert first['fix']['score']==POSE.score and first['skipped']==['task','banner']
    assert set(first['images'])=={'reward','interaction','strip'} and first['raw']['reward']
    assert cached['cache_hits']==['reward','interaction'] and not cached['raw']
    assert cached['lines']==first['lines'] and cached['engine']=='ONNX'
    assert data['image_frames'][-1]['prompt_visible']
    for row,frame in [(first,debug.frames[-2]),(data['image_frames'][-1],debug.wide[-1])]:
        for key,path in row['images'].items():
            with Image.open(folder/path) as image:
                assert image.tobytes()==frame.images[key].tobytes()
    print('PASS F6 focus, binding priority, repeat, success notice, PNG pixels and summary')


def triggers(r):
    debug = r.debug_capture
    perform_action(r,'save_debug_capture',{})
    assert saved(r,2)[1]['trigger']=='按钮'
    now = time.monotonic()
    r.tracker.recent = Recall(BOX,now,True)
    r.tracker.parts['声望'] = 20
    with patch.object(r,'render'),patch.object(r,'update_guide'):
        r.play.execute('recover',None,None,now)
        _,data = saved(r,3)
        assert data['trigger']=='快捷补记' and data['tracker']['recent']['num']==BOX
        assert data['tracker']['parts']=={'声望':20} and not r.tracker.parts
        r.play.execute('mark',BY_ID['BC0022'],None,now)
        assert saved(r,4)[1]['point']=='BC0022'
        perform_action(r,'toggle_spot_done',{'id':BY_ID['MB0004']})
        assert saved(r,5)[1]['point']=='MB0004'
        with patch.object(debug,'save') as write:
            r.confirm(BOX)
            perform_action(r,'toggle_spot_done',{'id':BY_ID['MB0004']})
            r.confirm(BY_ID['FC0004'],'开箱奖励')
            r.record_event(BY_ID['LP0017'],'迷失包裹拾取奖励')
            write.assert_not_called()
    before = set(debug.directory.iterdir())
    with patch.object(Path,'rename',side_effect=PermissionError):
        assert debug.save(debug.snapshot(r,'按钮'))
        assert '失败' in debug.finished.get(timeout=5)[1]
    assert set(debug.directory.iterdir())==before
    print('PASS inherited folder and file ACLs, failed rename cleans only the temporary sample')
    debug.directory = debug.directory/'unwritable'
    debug.directory.write_text('file','utf8')
    r.confirm(BY_ID['BC0023'])
    assert BY_ID['BC0023'] in r.done
    trigger,status = debug.finished.get(timeout=5)
    assert trigger=='手动标记' and '失败' in status
    print('PASS button, recover, mark, map, state before reset, no auto/duplicate/undo, disk failure')


def retention(r):
    debug = r.debug_capture
    debug.frames.clear()
    debug.wide.clear()
    debug.logs.clear()
    r.reader = type('Stub',(),{'engine':'Windows'})()
    with patch('time.monotonic',return_value=100.) as clock:
        for i in range(108):
            at = clock.return_value = 100+i*.16
            debug.report('等待',(BOX,))
            debug.scan(r,[None,None,Image.new('L',(2,2))],None,(at,42,0,POSE,False,None,False),None,(BOX,))
        assert len(debug.frames)==50
        clock.return_value += 1
        sample = debug.snapshot(r,'F6')
        assert 43<=len(sample.frames)<=44 and all(clock.return_value-f.data['at']<=8 for f in sample.frames)
        assert 14<clock.return_value-sample.summary['logs'][0]['at']<=15
        clock.return_value += 8
        assert debug.snapshot(r,'F6') is None and not debug.frames
    r.reader = None
    print('PASS 50-frame bound, 8 second window, 15 second logs and expiry while paused')


if __name__=='__main__':
    r,g,tmp = create()
    try:
        g['ROOT'] = Path(tmp.name)/'outputs'
        folder = g['ROOT'].parent/'work'/'debug_captures'
        assert not build_state(r)['debug_capture'] and not folder.exists()
        perform_action(r,'save_debug_capture',{})
        assert r.debug_capture is None and not folder.exists()
        perform_action(r,'set_debug_capture',{'enabled':True})
        assert r.debug_capture.directory==folder and not r.pad.path.exists()
        r.live = True
        collect(r,g,'Windows')
        collect(r,g,'ONNX')
        old = r.debug_capture
        old.frames[0].ocr['raw'][2].append('仅测试现场可见')
        assert '仅测试现场可见' not in json.dumps(build_state(r),ensure_ascii=False)+r.build_diagnosis_text()
        hotkey(r,g)
        triggers(r)
        retention(r)
        perform_action(r,'set_debug_capture',{'enabled':False})
        assert not old.frames and not old.wide and not old.logs
        assert r.debug_capture is None and not r.pad.path.exists()
        g['FROZEN'],g['DATA_DIR'] = True,Path(tmp.name)/'user'
        r.set_debug_capture(True)
        assert not r.debug_capture.frames and r.debug_capture.directory==g['DATA_DIR']/'debug_captures'
        assert not r.debug_capture.directory.exists()
        g['capture'].assert_not_called()
        print('PASS default off, session only, no writes until triggered, isolated frozen data path')
    finally:
        r.root.destroy()
        tmp.cleanup()
