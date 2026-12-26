"""模拟免安装版的脚本目录与独立 LOCALAPPDATA，不启动游戏或真实 OCR。"""
import os
from pathlib import Path
import runpy
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]/'outputs'
sys.path.insert(0,str(ROOT))


def check(folder: Path):
    from locator import BASE, DATA_DIR, FROZEN
    from task_reader import Reader
    assert FROZEN and DATA_DIR==folder/'SilverPalaceAssistant'
    assert BASE==DATA_DIR/'library-map'
    BASE.mkdir(parents=True)
    user = DATA_DIR/'library-user'
    user.mkdir()
    source = ROOT if (ROOT/'chests.json').exists() else ROOT/'library-map'
    for name in ['gucia.json','chests.json','districts.json','explore.json','quests.json']:
        shutil.copyfile(source/name,BASE/name)
    if (source/'objectives.json').exists():
        shutil.copyfile(source/'objectives.json',BASE/'objectives.json')
    with patch('task_reader.threading.Thread.start'),patch('task_reader.subprocess.Popen') as proc:
        pipe = proc.return_value.__enter__.return_value
        pipe.stdout.readline.side_effect = [b'READY',b'[{"y":16,"text":"test"}]']
        reader = Reader('Windows')
        reader.jobs.put(None)
        reader.run()
        command = proc.call_args.args[0]
        script = Path(command[command.index('-File')+1])
        assert script==ROOT/'read_tasks.ps1' and script.is_file()
        assert not reader.failed and reader.engine=='Windows'
        assert pipe.stdin.write.call_count==1 and pipe.stdout.readline.call_count==2
        assert reader.results.empty() and not reader.cache.slots and reader.stats['frames']==0
    g = runpy.run_path(str(ROOT/'radar.pyw'))
    assert g['SAVE']==user/'progress.json'
    root = g['tk'].Tk()
    root.withdraw()
    try:
        radar = g['Radar'](root)
        radar.live = True
        radar.report('测试：冻结版诊断路径')
        log = user/'recognition.log'
        assert radar.diagnostics.path==log and '冻结版诊断路径' in log.read_text('utf8')
        assert not (BASE/'recognition.log').exists()
    finally:
        root.destroy()
    print('PASS frozen OCR launch command and persistent local diagnostic write')


if __name__=='__main__':
    with TemporaryDirectory() as tmp, patch.object(sys,'frozen',True,create=True), \
            patch.dict(os.environ,LOCALAPPDATA=tmp):
        check(Path(tmp))
