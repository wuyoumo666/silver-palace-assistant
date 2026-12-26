"""不读取个人进度或桌面。可选参数为作者 ZIP 或解压目录。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import BadZipFile, ZipFile
import json
import os
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / 'outputs'))
from library_import import install, ready, Pack, AUTHOR, decode_tables, build_points


def rejected(action, errors):
    try:
        action()
    except errors:
        return
    raise AssertionError('应当拒绝异常输入')


def failures(folder: Path):
    dest = folder / 'library-map'
    dest.mkdir()
    sentinel = dest / 'city.png'
    sentinel.write_bytes(b'keep')
    bad = folder / 'bad.zip'
    bad.write_bytes(b'not a zip')
    rejected(lambda: install(bad, dest), BadZipFile)
    with ZipFile(bad, 'w') as z:
        z.writestr('project/data.js', 'const DEFAULT_REGIONS = alert(1)')
        z.writestr('../outside', 'unexpected')
    rejected(lambda: install(bad, dest), ValueError)
    rejected(lambda: Pack(folder, None).read('assets/../secret.webp'), ValueError)
    with patch('socket.create_connection', side_effect=AssertionError('禁止联网')):
        rejected(lambda: install(None, dest), ValueError)
    with patch('library_import.build_points', side_effect=InterruptedError):
        rejected(lambda: install(bad, dest), InterruptedError)
    assert not (folder / 'outside').exists() and sentinel.read_bytes() == b'keep'
    assert not list(folder.glob('gucia-*')) and not ready(dest)
    print('PASS damaged ZIP, no JS execution, path checks, offline, interrupted import')


def packaged(folder: Path):
    with patch.object(sys, 'frozen', True, create=True), patch.dict(os.environ, LOCALAPPDATA=str(folder)):
        env = runpy.run_path(str(HERE / 'outputs' / 'locator.py'))
    assert env['BASE'] == env['LIBRARY'] == folder / 'SilverPalaceAssistant' / 'library-map'
    assert env['ROOT'] == HERE / 'outputs'
    print('PASS isolated EXE map path')


def local_pack(folder: Path):
    source = folder / 'map'
    source.mkdir()
    (source / 'data.js').write_bytes(b'test')
    zipped = folder / 'local.zip'
    with ZipFile(zipped, 'w') as archive:
        archive.write(source / 'data.js', 'library-main/data.js')
    with ZipFile(zipped) as archive:
        for pack in (Pack(source, None), Pack(zipped, archive)):
            assert pack.read('data.js', 4) == b'test'
            rejected(lambda: pack.read('data.js', 3), ValueError)
            pack.remaining = 3
            rejected(lambda: pack.read('data.js'), ValueError)
    zipped.write_bytes(zipped.read_bytes()[:-20])
    rejected(lambda: install(zipped, folder / 'library-map'), BadZipFile)
    print('PASS local ZIP and folder, file and total size limits, truncated ZIP')


def v103_format(folder: Path):
    from PIL import Image
    from atlas_data import ALIASES, BY_ID, load_progress

    wrapper = (
        '((tables) => {\n'
        '  const points = [];\n'
        '  for (const [fields, columns, records] of tables) {\n'
        '    for (const row of records) {\n'
        '      const point = {};\n'
        '      for (let i = 0; i < fields.length; i++) point[fields[i]] = row[columns[i]];\n'
        '      points[row[0]] = point;\n'
        '    }\n'
        '  }\n'
        '  return points;\n'
        '})('
    )
    table_src = folder / 'v103'
    (table_src / 'assets' / 'floors').mkdir(parents=True)
    (table_src / 'assets' / 'screenshots').mkdir(parents=True)

    def make_webp(rel: str, size=(16, 16)):
        p = table_src / rel
        Image.new('RGB', size, (80, 90, 100)).save(p, 'WEBP')

    make_webp('assets/floors/floor_11601.webp', (64, 64))
    for name in ('SE1201', 'BC0001', 'BK0701', 'ST0301', 'SC1101', 'ER0401'):
        make_webp(f'assets/screenshots/{name}.webp')

    regions = [{'name': f'区{i}', 'points': [[0, 0], [100, 0], [100, 100]]} for i in range(12)]
    rows = [
        [0, 'BC0001', 'chest', 'chest_white', '基础宝箱-区0', [100, 100], './assets/screenshots/BC0001.webp', None, None, None],
        [1, 'BK0701', 'collect', 'catalog_book', '典籍馆藏-区0', [120, 120], './assets/screenshots/BK0701.webp', '《报告》', {'hint': '找写生女子'}, None],
        [2, 'ST0301', 'collect', 'catalog_story', '街谈巷议-区0', [140, 140], './assets/screenshots/ST0301.webp', '天才与怪才', {'gate': '完成前置', 'place': '公园'}, None],
        [3, 'SC1101', 'collect', 'collect_special', '特殊收藏品-区0', [160, 160], './assets/screenshots/SC1101.webp', '无名勋章', None, None],
        [4, 'ER0401', 'errand', 'errand_talk', '市民差事-区0', [180, 180], './assets/screenshots/ER0401.webp', '测试差事', None, {'first': 'k1'}],
    ]
    fields = ['id', 'categoryId', 'itemId', 'name', 'pos', 'image', 'title', 'catalog', 'errand']
    cols = [1, 2, 3, 4, 5, 6, 7, 8, 9]
    table_payload = json.dumps([[fields, cols, rows]], ensure_ascii=False)
    (table_src / 'data.js').write_text(
        f'const markersData = {wrapper}{table_payload});\n'
        f'const DEFAULT_REGIONS = {json.dumps(regions, ensure_ascii=False)};\n',
        'utf8',
    )
    (table_src / 'indoor-data.js').write_text(
        'window.INDOOR = {"scenes":[{"id":"current_indoor_116","name":"区0·下水道","region":"区0",'
        '"floors":[{"id":"floor_11601","label":"地下一层","img":"./assets/floors/floor_11601.webp","w":64,"h":64,"box":[0,0,64,64]}],'
        '"entries":[{"id":"SE1201","pos":[100,100],"img":"./assets/screenshots/SE1201.webp"}]}]};',
        'utf8',
    )
    (table_src / 'surface-routes.js').write_text('const SURFACE_ROUTES = {};', 'utf8')
    (table_src / 'i18n-data.js').write_text('window.I18N = {"zh":{"k1":"第一步"}};', 'utf8')

    out = folder / 'v103-out'
    (out / 'atlas').mkdir(parents=True)
    (out / 'puzzles').mkdir(parents=True)
    build_points(Pack(table_src, None), out, lambda _: None)
    explore = json.loads((out / 'explore.json').read_text('utf8'))
    gucia = json.loads((out / 'gucia.json').read_text('utf8'))
    names = explore['layers']['藏品']['names']
    assert '典籍馆藏·《报告》' in names and '街谈巷议·天才与怪才' in names and '特殊收藏品·无名勋章' in names
    hints = {v['id']: v.get('hint', '') for v in gucia['points'].values()}
    assert '找写生女子' in hints['BK0701'] and '前置：完成前置' in hints['ST0301']
    assert (out / 'puzzles' / 'ER0401.webp').is_file()

    # 拒绝伪造函数体、越界列与缺口索引
    rejected(lambda: decode_tables('((tables) => { alert(1); })([])'), ValueError)
    rejected(lambda: decode_tables(f'{wrapper}[[["id"],[9],[[0,"BC0001"]]]])'), ValueError)
    rejected(lambda: decode_tables(f'{wrapper}[[["id"],[1],[[2,"BC0001"]]]])'), ValueError)

    # 验证 v1.0.3 合并别名 EG0901 -> EG0902（旧图原样保留，新图下线 EG0901 后自动映射）
    assert ALIASES.get('EG0901') == 'EG0902'
    if 'EG0902' in BY_ID:
        prog = folder / 'eg0901.json'
        prog.write_text(json.dumps({'__idScheme': 'region-blocks-v1', 'EG0901': True}), 'utf8')
        v103_ids = {k: v for k, v in BY_ID.items() if k != 'EG0901'}
        with patch.dict(BY_ID, v103_ids, clear=True):
            nums, _, ignored = load_progress(prog)
        assert nums == [BY_ID['EG0902']] and not ignored
    print('PASS v1.0.3 table markersData, new collectibles, quest image, safety checks and EG0901 alias')


def drop_handle(*paths: Path) -> int:
    import ctypes as ct
    import struct
    data = struct.pack('<IiiII',20,0,0,0,1)+('\0'.join(map(str,paths))+'\0\0').encode('utf-16-le')
    kernel = ct.windll.kernel32
    kernel.GlobalAlloc.restype = kernel.GlobalLock.restype = ct.c_void_p
    handle = kernel.GlobalAlloc(0x42,len(data))
    assert handle
    address = kernel.GlobalLock(ct.c_void_p(handle))
    assert address
    ct.memmove(address,data,len(data))
    kernel.GlobalUnlock(ct.c_void_p(handle))
    return handle

def send_drop(window, *paths: Path):
    import win32con as wc
    import win32gui as gui
    hwnd = gui.GetParent(window.winfo_id())
    assert gui.GetWindowLong(hwnd,wc.GWL_EXSTYLE) & wc.WS_EX_ACCEPTFILES
    gui.SendMessage(hwnd,wc.WM_DROPFILES,drop_handle(*paths),0)


def drops(ui,folder: Path):
    import time
    root = ui.root
    sample = folder/'白银之城 地图.ZIP'
    sample.write_bytes(b'broken')
    with patch.object(ui,'start') as start:
        for wrong in [(sample,sample), (folder/'sample.crdownload',), (folder/'progress.json',)]:
            send_drop(root,*wrong)
            root.update()
            start.assert_not_called()
        for path in (sample,folder):
            send_drop(root,path)
            root.update()
            start.assert_called_once_with(path)
            start.reset_mock()
        ui.running = True
        send_drop(root,sample)
        root.update()
        start.assert_not_called()
        ui.running = False
    send_drop(root,sample)
    stop = time.monotonic()+5
    root.update()
    while ui.running:
        assert time.monotonic()<stop
        time.sleep(.01)
        root.update()
    assert 'ZIP 不完整' in ui.status.cget('text')
    assert ui.drop.cget('state')=='normal' and not ui.success
    print('PASS native ZIP and folder drop, CJK, multiple, wrong type, busy and retry')


def setup_links(folder: Path):
    import tkinter as tk
    from library_setup import Setup
    root = tk.Tk()
    root.withdraw()
    try:
        with patch('library_setup.webbrowser.open') as browse, patch('library_setup.install') as submit:
            ui = Setup(root, folder / 'library-map',auto_scan=False)
            browse.assert_not_called()
            ui.online.invoke()
            url = AUTHOR+'/releases/latest'
            browse.assert_called_once_with(url)
            ui.open_author()
            browse.assert_called_with(AUTHOR)
            submit.assert_not_called()
            assert not ui.running and 'Gucia Library' in ui.online.cget('text')
            labels = '\n'.join(w.cget('text') for w in root.winfo_children() if isinstance(w, tk.Label))
            assert '无合作' in labels and 'Web.zip' in labels and 'Offline ZIP' in labels
            browse.return_value = False
            ui.online.invoke()
            assert url in ui.status.cget('text')
            with patch.object(root,'clipboard_clear'),patch.object(root,'clipboard_append') as copy:
                ui.online.invoke()
                copy.assert_called_once_with(url)
            with patch.object(ui, 'start') as start, patch('library_setup.filedialog.askopenfilename', return_value='map.zip'), \
                    patch('library_setup.filedialog.askdirectory', return_value='map'):
                ui.drop.invoke()
                start.assert_called_once_with(Path('map.zip'))
                start.reset_mock()
                ui.zip.invoke()
                start.assert_called_once_with(Path('map.zip'))
                ui.folder.invoke()
                start.assert_called_with(Path('map'))
        drops(ui,folder)
    finally:
        root.destroy()
    print('PASS direct ZIP link and author link, browser fallback and both local import buttons')


def public_resources(app):
    import math
    import numpy as np
    from PIL import Image
    from locator import BASE, ROOT
    from observations import HAS_VISION, ICON, icon_score
    from public_guides import GUIDES, HINTS, supplement
    from quests import QIDS, RAW, Journal
    from task_tracker import Tracker
    from route_plan import streets

    assert not any((ROOT/name).exists() for name in (
        'chest.png','reward.png','reward_digits.json','prompt.png','roads.json','objectives.json'))
    assert not (BASE/'roads.json').exists() and not (BASE/'objectives.json').exists()
    assert HAS_VISION, '需要 Windows 中英文字体才能验证自动生成的参考图'
    for side in (20,25,30):
        tile = Image.new('L',(35,35),60)
        icon = ICON.resize((side,side))
        tile.paste(icon,((35-side)//2+2,(35-side)//2),icon)
        assert icon_score(np.asarray(tile,'f'))>.73
    assert icon_score(np.full((35,35),60,'f'))<.58

    assert len(GUIDES)==39 and len(HINTS)==20
    for key,(title,steps) in GUIDES.items():
        assert RAW[key]['title']==title and RAW[key]['steps']==[label for label,_ in steps]
    renamed = {'ER0801':dict(title='另一项任务',role=True,steps=['保留原包说明'])}
    supplement(renamed)
    assert renamed['ER0801']['steps']==['保留原包说明']
    tracker = Tracker(app.plan.spots)
    for at in (10,10.25):
        tracker.tracking(['市民差事·开箱快乐','观察四份快递包裹'],at,set())
    assert (tracker.current,tracker.step)==(QIDS['ER0801'],2)
    for at in (11,11.25):
        tracker.tracking(['开箱快乐','找登记员，清点货物'],at,set())
    assert tracker.current==QIDS['ER0801'] and tracker.step is None
    journal = Journal(ROOT/'test-state.json')
    journal.steps['ER0801'] = 99
    assert journal.step(QIDS['ER0801'])==len(RAW['ER0801']['steps'])-1
    assert not journal.path.exists()

    route = app.roads.path((1268,1268),(1512,1292))
    assert len(route)>3 and min(math.dist(p,(1384,1296)) for p in route)>90
    assert not app.roads.path((0,0),(1512,1292))
    blank = ROOT/'empty.png'
    Image.new('L',(3072,2048)).save(blank)
    assert not streets(blank)
    print('PASS public icon, guides, ambiguous step, old saves, streets and fallback')


def public_pass(app):
    from PIL import Image
    from atlas_data import BY_ID
    from locator import Fix
    from observations import ICON
    n = BY_ID['FC0406']
    app.live = True
    with patch('time.monotonic') as clock:
        for i,y in enumerate((317,320,323,326,329,332)):
            clock.return_value = 30+i*.15
            app.fix = Fix(2281,y,0,.76)
            frame = Image.new('RGB',(192,192))
            frame.paste(app.city.crop((2227,y-54,2335,y+54)).resize((160,160)),(16,16))
            app.observe(frame)
        assert app.deferred=={n} and not app.done and not app.inferred
        frame.paste(ICON,(104,72),ICON)
        clock.return_value += .15
        app.observe(frame)
        assert not app.deferred and not app.done and not app.inferred
    app.manual(None)
    print('PASS public moving map, deferred only and icon recovery without private templates')


def startup():
    import tkinter as tk
    import capture
    from atlas_data import INFO, BY_ID, load_progress, export_progress
    from locator import BASE, ROOT, LIBRARY, Fix
    assert BASE == LIBRARY and (ROOT.parent / 'test-only').is_file()
    from quests import QUESTS
    from atlas_panel import load_picture, GUIDES
    from desk import GROUPS

    def check(root):
        app = root.test_app
        assert not app.live and not app.done
        from observations import HAS_TEMPLATES
        assert not HAS_TEMPLATES
        public_pass(app)
        pose = Fix(1376,532,0,.78)
        app.apply_text([[],[],[],['F 开启宝箱']],pose,False,1)
        assert not app.done
        for at in [1.5,2]:
            app.apply_text([[],[],['盎司 ×2000','声望 ×20'],[]],None,False,at)
        assert app.done==[BY_ID['FC0304']] and len(app.history)==1
        app.restore(BY_ID['FC0304'])
        assert not app.done and not app.history
        start = [[],[],[],['开启宝箱']]
        paid = [[],[],['反应釜晶体 ×10','盎司 ×2000','声望 ×20'],[]]
        empty = [[],[],[],[]]
        for i,x in enumerate((2294,2287,2281,2275,2268)):
            app.apply_text(start if i==0 else paid if i==4 else empty,Fix(x,325,0,.76),False,10+i*.34)
        assert app.done==[BY_ID['FC0406']]
        app.restore(BY_ID['FC0406'])
        for i,y in enumerate((1572,1576,1580,1584,1586,1586,1586)):
            app.apply_text(start if i==0 else paid if i>=5 else empty,Fix(1287,y,0,.76),False,20+i*.34)
        assert not app.done and not app.history
        print('PASS public map sprint and same-tier crossing without private templates')
        print('PASS Library ordinary chest without templates, duplicate suppression and undo')
        assert set(app.plan.spots) == set(INFO) and len(INFO) == len(BY_ID)
        assert set(app.plan.categories) <= {item for group in GROUPS.values() for item in group}
        assert not app.roads.edges
        public_resources(app)
        assert all(s.name in GUIDES for s in app.plan.spots.values() if s.category == '解谜')
        app.ui.chests()
        for key in ('FC0504', 'SF0102', 'PG0501', 'FC1201'):
            n = BY_ID[key]
            s = app.plan.spots[n]
            app.manual(Fix(round(s.x), round(s.y), 0, 1))
            app.under = s.underground
            app.plan.selected = {s.category}
            app.plan.pinned = n
            app.render()
            assert app.atlas.target == n
            if s.underground:
                assert app.atlas.entry and app.atlas.floor
            load_picture(key, 160, 90, None)
        assert app.plan.spots[BY_ID['SF0102']].code == '0322'
        app.ui.tasks()
        for key in ('EA0502', 'RM0501'):
            app.book.show(BY_ID[key])
            app.render()
        num = BY_ID['FC0504']
        app.confirm(num)
        assert num in app.done
        app.restore(num)
        assert num not in app.done
        backup = BASE.parent / 'roundtrip.json'
        export_progress(backup, list(INFO))
        nums, extra, ignored = load_progress(backup)
        assert set(nums) == set(INFO) and not extra and not ignored
        print('PASS startup, atlas, safe, puzzle, floor, tasks, mark/restore, progress', len(nums), len(QUESTS))
        root.after_idle(root.destroy)

    from desk import Desk
    original = Desk.__init__

    def register(desk, app):
        app.root.test_app = app
        original(desk, app)

    with patch.object(Desk, '__init__', register), patch.object(tk.Tk, 'deiconify', check), patch.object(capture, 'game', return_value=None), \
         patch.object(capture, 'capture', side_effect=AssertionError), \
         patch('tkinter.messagebox.showerror', side_effect=lambda *args: print(args)):
        runpy.run_path(str(HERE / 'outputs' / 'radar.pyw'), run_name='__main__')


def complete(folder: Path, source: Path):
    output = folder / 'outputs'
    output.mkdir()
    (folder / 'test-only').touch()
    for pattern in ('*.py', '*.pyw', '*.ps1'):
        for path in (HERE / 'outputs').glob(pattern):
            shutil.copyfile(path, output / path.name)
    dest = output / 'library-map'
    user = output / 'library-user'
    user.mkdir()
    (user / 'progress.json').write_text('[]', 'utf8')
    print(install(source, dest))
    assert ready(dest) and json.loads((user / 'progress.json').read_text('utf8')) == []
    with ZipFile(dest / 'streets_tiles.zip') as tiles:
        assert len(tiles.namelist()) == 384 and not tiles.testzip()
    script = folder / 'work' / 'test_library.py'
    script.parent.mkdir()
    shutil.copyfile(__file__, script)
    subprocess.run([sys.executable, '-B', '-X', 'utf8', str(script), '--child'], cwd=folder, check=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--child']:
        startup()
    else:
        with TemporaryDirectory() as temp:
            failures(Path(temp))
            packaged(Path(temp))
            local_pack(Path(temp))
            v103_format(Path(temp))
            setup_links(Path(temp))
            if len(sys.argv) == 2:
                complete(Path(temp), Path(sys.argv[1]).resolve())
