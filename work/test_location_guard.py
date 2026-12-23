"""只回放本地图片，不从桌面取图，也不写真实进度。"""
import math
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from preview_ui import create
from test_close_chests import p, scene, absent, city
from locator import Locator


def locations():
    live = Image.open('work/live.png')
    sample = Image.open('work/sample.png').crop((95,47,287,239))
    loc = Locator(city)
    for frame,xy in [(live,(2081,490)),(sample,(2019,727))]:
        for a in range(0,360,7):
            fix = loc.locate(frame.rotate(-a,Image.Resampling.BILINEAR))
            assert fix and math.dist((fix.x,fix.y),xy)<3,(a,fix)
    assert not loc.locate(Image.new('RGB',(192,192)))
    twin = city.copy()
    twin.paste(city.crop((1992,400,2172,580)),(1192,400))
    assert Locator(twin).locate(live) is None
    loc = Locator(city)
    assert loc.track(live).x==2081
    assert loc.track(sample) is None and loc.last.x==2081
    assert loc.track(live).x==2081 and not loc.candidate
    assert loc.track(Image.open('work/check0.png')) is None
    assert loc.track(Image.open('work/check5.png')).x==1796
    print('PASS 104 rotations, blank, duplicate street, transient jump, relocation')


def replay():
    r,g,tmp = create()
    try:
        still = scene(p)
        r.live = True
        with patch.object(r,'read_tasks'),patch.dict(g,capture=lambda *_:absent,
                chest_scene=lambda *_:Image.new('RGB',(262,185))), \
                patch.object(r.locator,'track',return_value=p),patch('time.monotonic') as clock:
            for i in range(27):
                clock.return_value = 20+i*.12
                r.process_frame(still,42)
            assert not r.inferred and not r.done and not r.observer.group_clear
            for i in range(16):
                moving = still.copy()
                moving.putpixel((6,6),(i+1,0,0))
                clock.return_value = 24+i*.12
                r.process_frame(moving,42)
            assert set(r.inferred)=={104010,102025} and not r.done
        r.manual(None)
        r.save([],True)
        r.live = True
        with patch.object(r,'read_tasks'),patch('time.monotonic') as clock:
            for path in sorted(Path('work/reward_sample').glob('*_r.png')):
                clock.return_value = int(path.name.split('_')[0])/100
                stem = path.stem[:-2]
                prompt = Image.open(path.with_name(stem+'_p.png'))
                g['capture'] = lambda *args,**kw: Image.open(path) if kw else prompt
                r.process_frame(Image.open(path.with_name(stem+'.png')),42)
                # 两段实录间隔 35.81 秒，位置跨越 56 个地图像素，首帧必须复核。
                if path.name=='06790_110107_0_r.png':
                    assert r.status=='复核位置' and not r.fix and r.locator.candidate.x==1378
                else:
                    assert r.fix and r.status=='已定位',path
            assert r.done==[110107],r.done
        print('PASS 27 static frames, recovery and 27 real frames with one delayed reward')
        r.manual(None)
        r.save([])
        r.live = True
        folder = Path('work/reward_sample')
        frozen = Image.open(folder/'11541_110107_1.png')
        with patch.object(r,'read_tasks'),patch('time.monotonic') as clock:
            for i,stem in enumerate(['11541_110107_1']*10+['11770_110107_0']):
                clock.return_value = 200+i*.12
                g['capture'] = lambda *args,**kw: Image.open(folder/(stem+('_r.png' if kw else '_p.png')))
                r.process_frame(frozen,42)
                assert r.done==([] if i<10 else [110107])
        print('PASS no confirmation from frozen prompt, fresh reward on static minimap')
        r.manual(None)
        r.save([])
        r.live = True
        with patch.object(r,'read_tasks'),patch('time.monotonic') as clock:
            background = Image.open('work/live.png')
            for i,image in enumerate([frozen,frozen,background,background,frozen]):
                clock.return_value = 240+i*.48
                stem = '11541_110107_1' if i<4 else '11770_110107_0'
                g['capture'] = lambda *args,**kw: Image.open(folder/(stem+('_r.png' if kw else '_p.png')))
                r.process_frame(image,42)
                if i==1:
                    assert r.observer.active
                if i in (2,3):
                    assert r.status=='复核位置' and r.observer.awaiting_reward()
                assert r.done==([] if i<4 else [110107])
        print('PASS real prompt and reward either side of a two-frame false jump')
    finally:
        r.root.destroy()
        tmp.cleanup()


if __name__=='__main__':
    locations()
    replay()
