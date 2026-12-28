"""离线回放。可重复传入「现场目录 预期编号」，无奖励用 -。只读指定的局部图，进度写入临时目录。"""
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

from PIL import Image
from preview_ui import create
from atlas_data import BY_ID
from debug_capture import REGIONS
from explore import Spot
from locator import Fix
from task_reader import Reader
from task_tracker import BASIC, PRECIOUS, STANDARD, Tracker, chest_loot, conflicting_loot


def parser_checks():
    assert chest_loot(['反 应 釜 品 体 巧','盎司',r'\ 1,000','声望xl()'])==BASIC
    assert chest_loot(['反应金品体x20','益司x4000',r'产望\40'])==PRECIOUS
    assert chest_loot(['反应签品体','xl()','盗益司',r'\2000','声望x20'])==STANDARD
    assert chest_loot(['盎司','×2','纸质书签×2','×10'])=={'盎司':None}
    assert chest_loot(['反应釜品体','0','盎司','物品x10'])=={'晶体':None,'盎司':None}
    assert chest_loot(['扣除盎司×1000','声望−10','反应釜品体','巧'])=={'晶体':5}
    rows = ['反应釜品体x5','盎司x1000','万物研究x2','纸质书签x2']
    assert chest_loot(rows+['xl()'])==BASIC
    assert chest_loot(rows+['x40'])=={'晶体':5,'盎司':1000}
    assert chest_loot(['声望2/0',r'盎司\2000']) is None
    assert chest_loot(['盎司x1000/'])=={'盎司':1000}
    assert chest_loot(['盎司x1000/2000']) is None
    assert chest_loot([r'益司\1000','盎司x2000']) is None
    for line in (r'盎 司 \ 0',r'盎 司 \ 10j0',r'盎 司 \ ] 000'):
        assert chest_loot([line])=={'盎司':None}
        assert chest_loot([line,'盎司×1000'])=={'盎司':1000}
    for line in (r'声 望 \ I()',r'声 望 \ l()','声望xI()','产里x10','声里x10'):
        assert chest_loot([line])=={'声望':10}
    assert chest_loot(['反应釜晶体x0','声望 0'])=={'晶体':None,'声望':None}
    assert chest_loot(['反应釜晶体x5盎司x1000声望x10'])==BASIC
    assert conflicting_loot(chest_loot(['盎司x2000']),'基础')
    print('PASS reward aliases, split amounts, stray numbers, fractions and conflicts')


def radius_checks():
    n = BY_ID['BC0905']
    t = Tracker({n:Spot(980,1165,'基础','基础宝箱',7,False,'')})
    for score,radius in ((.45,6),(.59,6),(.60,8),(.72,8)):
        assert t.reward_ids(Fix(980+radius,1165,0,score))==(n,)
        assert not t.reward_ids(Fix(981+radius,1165,0,score))
    assert not t.reward_ids(Fix(980,1165,0,.44))
    edge = Fix(988,1165,0,.70)
    blank = [[],[],[],[]]
    paid = [[],[],['反应釜晶体x5','盎司x1000','研究x2','纸质书签x2','声望x10'],[]]
    for i,rows in enumerate([blank,blank,blank[:3],paid[:3],paid,paid]):
        assert not t.feed(rows,edge,False,1+i*.2,set())
    assert t.feed(paid,edge,False,2.2,set(),0)[0]==n
    print('PASS BC0905 radius 6/8, three-region continuation, no text-only credit at 8px')


def replay(r,g,folder: Path,expected: str,source: str,reader: Reader | None):
    frames = json.loads((folder/'summary.json').read_text('utf8'))['frames']
    r.save([])
    r.tracker = Tracker(r.plan.spots,r.report)
    if reader:
        reader.clear_cache()
    hit = None
    with patch.object(r,'record_event',wraps=r.record_event) as record:
        for i,f in enumerate(frames,1):
            assert f['session']==frames[0]['session'] and f['status']=='done'
            names = REGIONS if 'interaction' in f['images'] else REGIONS[:3]
            if reader:
                parts = [Image.open(folder/f['images'][k]).convert('L') if k in f['images'] else None for k in names]
                reader.submit(parts,i)
                rows,seq = reader.results.get(timeout=8)
                assert seq==i and reader.engine==source
            else:
                rows = [f['lines' if k in f['cache_hits'] else source].get(k,[]) for k in names]
            r.fix,r.under = Fix(**f['fix']) if f['fix'] else None,f['underground']
            r.tracker.record_position(r.fix,f['at'])
            r.apply_text(rows,r.fix,r.under,f['at'],f['tier'],f['effect'])
            if r.done and hit is None:
                hit = i
        if expected=='-':
            record.assert_not_called()
            assert not r.done and not r.history and not r.inferred and hit is None
            assert json.loads(g['SAVE'].read_text('utf8'))==[]
            print(source,folder.name,'no records /',len(frames),flush=True)
            return
        record.assert_called_once()
    assert r.done==[BY_ID[expected]]==[row[0] for row in r.history] and not r.inferred
    assert json.loads(g['SAVE'].read_text('utf8'))==r.done
    assert json.loads(r.history_path.read_text('utf8'))==r.history
    print(source,expected,'frame',hit,'/',len(frames),r.history[0][1],flush=True)


def run(args: list[str]):
    assert len(args)%2==0,'每份现场需要目录和预期编号'
    r,g,tmp = create()
    try:
        for source in ('raw','lines','Windows','ONNX'):
            reader = Reader(source) if source in ('Windows','ONNX') else None
            try:
                end = time.monotonic()+12
                while reader and reader.busy and not reader.failed and time.monotonic()<end:
                    time.sleep(.01)
                if reader:
                    assert reader.engine==source and not reader.failed
                for path,expected in zip(args[::2],args[1::2]):
                    replay(r,g,Path(path),expected,source,reader)
            finally:
                if reader:
                    reader.close()
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()


if __name__=='__main__':
    parser_checks()
    radius_checks()
    if sys.argv[1:]:
        run(sys.argv[1:])
