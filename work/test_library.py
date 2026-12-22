"""不读取个人进度或桌面。可选参数为作者 ZIP 或解压目录。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import URLError
from zipfile import BadZipFile, ZipFile
import json
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / 'outputs'))
from library_import import install, ready, Pack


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
    with patch('library_import.urlopen', side_effect=URLError('offline')):
        rejected(lambda: install(None, dest), URLError)
    with patch('library_import.build_points', side_effect=InterruptedError):
        rejected(lambda: install(bad, dest), InterruptedError)
    assert not (folder / 'outside').exists() and sentinel.read_bytes() == b'keep'
    assert not list(folder.glob('gucia-*')) and not ready(dest)
    print('PASS damaged ZIP, no JS execution, path checks, offline, interrupted import')


def startup():
    import runpy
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
        pose = Fix(1376,532,0,.78)
        app.apply_text([[],[],[],['F 开启宝箱']],pose,False,1)
        assert not app.done
        for at in [1.5,2]:
            app.apply_text([[],[],['盎司 ×2000','声望 ×20'],[]],None,False,at)
        assert app.done==[BY_ID['FC0304']] and len(app.history)==1
        app.restore(BY_ID['FC0304'])
        assert not app.done and not app.history
        print('PASS Library ordinary chest without templates, duplicate suppression and undo')
        assert set(app.plan.spots) == set(INFO) and len(INFO) == len(BY_ID)
        assert set(app.plan.categories) <= {item for group in GROUPS.values() for item in group}
        assert not app.roads.edges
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
            if len(sys.argv) == 2:
                complete(Path(temp), Path(sys.argv[1]).resolve())
