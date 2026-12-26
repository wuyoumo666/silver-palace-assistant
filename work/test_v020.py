"""v0.2.0 的首次使用、地图确认、按键和离线回退。仅读写临时存档。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch, Mock
from zipfile import ZipFile

sys.path.insert(0,'outputs')
from benchmark_ocr import frames, clean
from gamepad import Controls, KEYBOARD, START_HINT, key_name
from hotkeys import Hotkeys
from library_setup import Setup, recent_map
from task_reader import Reader
import tkinter as tk


def wait(until, root=None):
    end = time.monotonic()+10
    while not until():
        assert time.monotonic()<end
        if root:
            root.update()
        time.sleep(.01)


def keys(folder):
    pad = Controls(folder/'controls.json')
    assert pad.bindings['键盘']==KEYBOARD
    assert not any(pad.bindings['鼠标'].values())
    expect = dict(map='F7',menu='F8',mark='F9',undo='Ctrl+F9',detail='F10',skip='F11',view='Alt+H',recover='未绑定')
    assert {k:key_name(v) for k,v in KEYBOARD.items()}==expect
    r = Mock(pad=pad)
    r.play.hwnd = 42
    r.play.targets.return_value = (7,8)
    hot = Hotkeys(r)
    held = set()
    with patch('hotkeys.down',side_effect=held.__contains__),patch.object(hot,'register'), \
            patch('hotkeys.gui.GetForegroundWindow',return_value=42),patch('hotkeys.time.monotonic') as clock:
        def sample(t,*codes):
            clock.return_value = t
            held.clear()
            held.update(codes)
            hot.poll(True,False)
        for action,codes in [('map',[118]),('menu',[119]),('detail',[121]),('skip',[122]),
                             ('view',[18,72]),('mark',[120]),('undo',[17,120])]:
            r.play.reset_mock()
            sample(0)
            sample(1,*codes)
            sample(1.95,*codes)
            if action in ('mark','undo'):
                r.play.execute.assert_not_called()
            sample(2.1,*codes)
            if action=='menu':
                r.play.toggle.assert_called_once()
            else:
                r.play.execute.assert_called_once()
                assert r.play.execute.call_args.args[0]==action
        r.play.reset_mock()
        sample(3)
        sample(4,120)
        sample(4.6,17,120)
        sample(6,17,120)
        r.play.execute.assert_not_called()
    pad.bind_key('键盘','menu',0)
    pad.bind_key('鼠标','menu',6)
    assert Controls(pad.path).bindings==pad.bindings
    pad.path.write_text(json.dumps(dict(keys=pad.keys,bindings={'键盘':{'map':112}})),'utf8')
    old = Controls(pad.path)
    assert old.bindings['键盘']['map']==112 and sum(old.bindings['键盘'].values())==112
    print('PASS defaults, disabled keys, real poll/hold and old bindings')


def download(folder):
    folder.mkdir()
    good = folder/'gucia-library-map-main (2).zip'
    old = folder/'gucia-library-map-old.zip'
    def sample(path,complete):
        with ZipFile(path,'w') as archive:
            for name in ('assets/map.webp','i18n-data.js','surface-routes.js'):
                archive.writestr('root/'+name,b'x')
            archive.writestr('root/data.js','const markersData = [{"image":"./assets/sample.webp"}]')
            archive.writestr('root/indoor-data.js','window.INDOOR = {"scenes":[{"floors":[],"entries":[]}]}')
            if complete:
                archive.writestr('root/assets/sample.webp',b'photo')
    sample(old,True)
    os.utime(old,(1,1))
    sample(folder/'other.zip',True)
    sample(folder/'gucia-library-map.zip.crdownload',True)
    assert recent_map(folder) is None
    root = tk.Tk()
    root.withdraw()
    try:
        with patch('library_setup.downloads_dir',return_value=folder),patch('library_setup.install') as install:
            ui = Setup(root,folder/'library-map')
            root.update()
            wait(lambda:not ui.searching,root)
            assert not ui.candidate
            sample(good,True)
            sample(folder/'gucia-library-map-missing.zip',False)
            (folder/'gucia-library-map-bad.zip').write_bytes(b'PK')
            ui.scan()
            wait(lambda:not ui.searching,root)
            assert ui.candidate==good and ui.quick.winfo_manager()=='pack'
            assert START_HINT in [c.cget('text') for c in root.winfo_children() if isinstance(c,tk.Label)]
            install.assert_not_called()
            with patch.object(ui,'start') as start:
                ui.quick.invoke()
                start.assert_called_once_with(good)
            # 兼容 v1.0.3 Releases 离线包命名与表格压缩 data.js
            v103 = folder/'Gucia-Library-v1.0.3-Web.zip'
            with ZipFile(v103,'w') as archive:
                for name in ('assets/map.webp','assets/sample.webp','i18n-data.js','surface-routes.js'):
                    archive.writestr('Gucia-Library-Web/'+name,b'x')
                archive.writestr(
                    'Gucia-Library-Web/data.js',
                    'const markersData = ((tables) => {\n'
                    '  const points = [];\n'
                    '  for (const [fields, columns, records] of tables) {\n'
                    '    for (const row of records) {\n'
                    '      const point = {};\n'
                    '      for (let i = 0; i < fields.length; i++) point[fields[i]] = row[columns[i]];\n'
                    '      points[row[0]] = point;\n'
                    '    }\n'
                    '  }\n'
                    '  return points;\n'
                    '})([[["image"],[1],[[0,"./assets/sample.webp"]]]]);',
                )
                archive.writestr('Gucia-Library-Web/indoor-data.js','window.INDOOR = {"scenes":[{"floors":[],"entries":[]}]}')
            os.utime(v103,(time.time()+10,time.time()+10))
            assert recent_map(folder)==v103
    finally:
        root.destroy()
    print('PASS valid recent ZIP only, no automatic import, shortcut hint and one-click selection')


def offline(kind):
    # 模拟系统组件不存在、已经启动后退出以及管道卡住。
    real = subprocess.Popen
    def process(*args,**kwargs):
        if kind=='absent':
            raise FileNotFoundError
        script = "import time;print('READY',flush=True);time.sleep(30)" if kind=='hang' else "print('READY',flush=True)"
        return real([sys.executable,'-c',script],**kwargs)
    with patch('task_reader.subprocess.Popen',side_effect=process):
        rd = Reader('Windows')
        try:
            wait(lambda:not rd.busy or rd.failed)
            assert not rd.failed
            for i,(parts,expected) in enumerate(frames()):
                if i>=2:
                    break
                rd.submit(parts,i)
                rows,meta = rd.results.get(timeout=10)
                assert meta==i and rd.engine=='ONNX' and not rd.failed
                assert [[clean(line) for line in region] for region in rows]==[[clean(line) for line in region] for region in expected],rows
            assert not rd.proc
            if kind=='absent':
                from PIL import Image
                from benchmark_ocr import SIZES
                for path in (Path('work/p0.png'),Path('work/reward_sample/11541_110107_1_p.png')):
                    if not path.is_file():
                        continue
                    for bg in (45,200):
                        parts = [Image.new('L',size,bg) for size in SIZES]
                        with Image.open(path) as icon:
                            parts[-1].paste(icon,(30,8))
                        rd.submit(parts,3)
                        rows,_ = rd.results.get(timeout=10)
                        assert '开启宝箱' in ''.join(rows[3])
        finally:
            rd.close()
    print('PASS ONNX det+rec and retry -',kind)


def default_engine():
    # 默认优先 Windows 识别，避免游戏前台时 CPU 版 ONNX 抢占导致超时。
    rd = Reader()
    try:
        wait(lambda:not rd.busy or rd.failed)
        assert rd.engine=='Windows' and rd.proc and not rd.failed
        rd.submit(next(frames())[0],123)
        rows,meta = rd.results.get(timeout=8)
        prompt = clean(''.join(rows[3]))
        assert meta==123 and prompt in ('开启宝箱','开启主箱'),rows
        assert clean(''.join(rows[0]))=='市民差事开箱快乐观察四份快递包裹',rows
        if Path('outputs/chests.json').exists():
            from task_tracker import CHEST_ACTION
            assert CHEST_ACTION.fullmatch(prompt)
    finally:
        rd.close()
    # 预先导入 ONNX，避免第三方库首次探测环境时触发 subprocess.Popen 干扰断言。
    import onnxruntime  # noqa: F401
    with patch('task_reader.subprocess.Popen',side_effect=AssertionError('unnecessary PowerShell')) as ps:
        rd = Reader('ONNX')
        try:
            wait(lambda:not rd.busy or rd.failed)
            assert rd.engine=='ONNX' and not rd.failed
            for i,(parts,expected) in enumerate(frames()):
                rd.submit(parts,i)
                rows,meta = rd.results.get(timeout=8)
                assert meta==i
                if expected[2]:
                    assert [clean(v) for v in rows[2]]==[clean(v) for v in expected[2]],rows
            ps.assert_not_called()
        finally:
            rd.close()
    with patch('offline_ocr.OfflineOCR',side_effect=OSError('model missing')):
        rd = Reader('ONNX')
        try:
            wait(lambda:not rd.busy or rd.failed)
            assert rd.engine=='Windows' and rd.proc and not rd.failed
        finally:
            rd.close()
    print('PASS default Windows OCR, explicit ONNX without PowerShell, all reward rows, missing model fallback')


def switch_engine():
    from preview_ui import create
    r,g,tmp = create()
    try:
        r.ui.expanded = True
        r.ui.settings()
        r.render()
        assert r.pad.ocr=='Windows'
        before = r.pad.bindings.copy()
        for choice in ('ONNX','Windows'):
            r.reader = old = Reader(r.pad.ocr)
            wait(lambda:not old.busy or old.failed)
            assert not old.failed and old.engine==r.pad.ocr
            r.ui.hit(489,480)[4]()
            assert old.closed and not r.reader
            restored = Controls(r.pad.path)
            assert restored.ocr==choice and restored.bindings==before
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
    print('PASS settings switch, engine closed, preference saved, bindings unchanged')


def update_and_reload(source: Path):
    import runpy
    from library_import import ready
    from locator import LIBRARY, BASE
    from streets import tiles
    assert BASE==LIBRARY and ready(BASE) and (BASE.parent.parent/'test-only').is_file()
    api = runpy.run_path('outputs/radar.pyw')
    root = tk.Tk()
    root.withdraw()
    radar = api['Radar'](root)
    radar.ui.expanded = True
    radar.ui.settings()
    radar.render()
    g = radar.__init__.__globals__
    folder = g['SAVE'].parent
    radar.pad.bind_key('键盘','menu',112)
    radar.confirm(next(iter(radar.plan.chests)),'快捷补记')
    snapshot = {p:p.read_bytes() for p in folder.glob('*.json')}
    assert g['SAVE'] in snapshot and radar.pad.path in snapshot
    with patch('os.startfile') as show:
        radar.ui.hit(272,480)[4]()
        show.assert_called_once_with(BASE.parent)
    from test_library import send_drop
    def drop_or_cancel(path=None):
        dialog = next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel)
                      and '地图资源' in w.title())
        if path:
            send_drop(dialog,path)
        else:
            dialog.event_generate('<Escape>')
            if dialog.winfo_exists():
                dialog.destroy()
    root.after(100,drop_or_cancel)
    radar.ui.hit(95,480)[4]()
    assert not radar.restart and all(p.read_bytes()==old for p,old in snapshot.items())
    before = (BASE/'gucia.json').stat().st_mtime_ns
    tiles()
    root.after(150,drop_or_cancel,source)
    radar.ui.hit(95,480)[4]()
    assert radar.restart and radar.closing and (BASE/'gucia.json').stat().st_mtime_ns!=before
    assert all(p.read_bytes()==old for p,old in snapshot.items())
    print('PASS real update button, tile release, preserved progress, keys, open folder and restart request')


if __name__=='__main__':
    if len(sys.argv)==2:
        update_and_reload(Path(sys.argv[1]))
        sys.exit()
    with tempfile.TemporaryDirectory() as t:
        keys(Path(t))
        download(Path(t)/'Downloads')
    default_engine()
    if Path('outputs/chests.json').exists():
        switch_engine()
    for kind in ('absent','exit','hang'):
        offline(kind)
