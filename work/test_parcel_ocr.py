"""只在内存给本地公开图鉴叠字，验证包裹复读、误报、点位归属与四区识别耗时。"""
import json
import sys
import time
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0,'outputs')
from atlas_data import BY_ID
from benchmark_ocr import SIZES
from explore import Planner
from locator import BASE, Fix
from task_reader import ParcelReader, Reader, parcel_box
from task_tracker import Tracker, package_reward
from test_reader_contrast import frames

POSITIVE = ('迷失包裹 ×1','迷失包裹×1','迷失包裹 x1','迷失包裹 × 1','迷失包裹X1')
NEGATIVE = ('迷失包装 ×1','迷失包裹 ×10','迷失包裹 ×11','迷失包裹 ×2','迷失包裹 1/3',
            '交付 迷失包裹 ×1','任务 迷失包裹 ×1','迷失包裹 ×17','迷失包裹','收集迷失包裹×1',
            '迷失包袋×1','遗失包裹 ×1','寻找迷失包裹 1/1','迷失包裹×0','迷失包裹×1/2',
            '迷失包裹 ×100','迷失包裹 1.0','迷失包裹 1%','迷失包裹 +11','迷失包裹×12')
FONTS = ('msyh.ttc','simhei.ttf','Deng.ttf','outputs/font/SourceHanSansCN-Regular.otf',
         'msyhbd.ttc','msyhl.ttc','Dengb.ttf')
PICKUP = '迷失包裹×1'


def samples(count: int,negative: bool,seed: int = 20261226):
    # 偶数下标用于调试，回归只用另一半背景。图像不落盘，报告不含识别原文。
    paths = sorted(p for p in Path('outputs/atlas').glob('*.webp') if p.stem.startswith(('BC','FC','LC')))[1::2]
    assert paths,'缺少本地图鉴'
    rnd = np.random.default_rng(seed+int(negative))
    rnd.shuffle(paths)
    w,h = SIZES[2]
    for i in range(count):
        with Image.open(paths[i%len(paths)]) as src:
            sx,sy = int(rnd.integers(190,src.width-w-80)),(src.height-h)//2
            part = src.crop((sx,sy,sx+w,sy+h)).convert('L')
        size = int(rnd.integers(17,28))
        font = ImageFont.truetype(str(rnd.choice(FONTS)),size)
        label = NEGATIVE[i%len(NEGATIVE)] if negative else str(rnd.choice(POSITIVE))
        x = int(rnd.integers(54,max(55,min(w-round(font.getlength(label))-13,142))))
        y = int(rnd.integers(28,h-65))
        if i%4 in (0,1):
            area = (14,y-5,w-3,y+size+13)
            strip = part.crop(area)
            part.paste(Image.blend(strip,Image.new('L',strip.size,30),.48),area)
        draw = ImageDraw.Draw(part)
        if i%2:
            draw.rounded_rectangle((x-size-17,y,x-10,y+size+5),4,fill=76,outline=195,width=2)
            draw.ellipse((x-size-12,y+5,x-16,y+size-2),fill=225)
        draw.text((x,y),label,font=font,fill=int(rnd.integers(234,255)),
                  stroke_width=int(rnd.integers(1,3)),stroke_fill=30)
        if i%4==2:
            part = part.resize((w*9//10,h*9//10)).resize((w,h))
        yield part


def digits():
    # 连续重复输出的一个字与空白分隔的两位数字不能混淆。
    alphabet = ['',*'迷失包裹×10']
    model = Mock()
    model.get_inputs.return_value = [Mock()]
    model.get_inputs.return_value[0].name = 'data'
    reader = ParcelReader(model,alphabet)
    for tail,confidence,expected in (([6,6],.99,'1'),([6,0,6],.99,'11'),([6,7],.99,'10'),([6],.51,'')):
        scores = np.eye(len(alphabet),dtype=np.float32)[[1,1,2,3,4,5,*tail]]
        scores[-1] *= confidence
        model.run.return_value = [scores[None]]
        got = reader.read(Image.new('L',(130,20)))
        assert got==('迷失包裹×'+expected if expected else '')


def guards():
    digits()
    part = Image.new('L',SIZES[2],50)
    assert parcel_box(part) is None
    ImageDraw.Draw(part).text((78,60),PICKUP,font=ImageFont.truetype('msyh.ttc',22),fill=250)
    assert parcel_box(part) is not None
    for tail in ('0','１','℃','/3','％','迷失包裹×2','任务'):
        assert not package_reward([PICKUP,tail])
    assert not package_reward(['迷失包裹','×1'])
    assert not package_reward(['迷失包裹×2',PICKUP])
    assert package_reward(['已获得 迷失包裏 ×１','公'])
    model = ParcelReader(Mock(),[])
    with patch.object(model,'read',return_value=PICKUP) as read:
        for rows in (['任务',PICKUP],['迷失包×1','0'],['迷失包裹×10'],['声望×10'],['迷失包装x1']):
            assert model.review(part,rows) is None
        read.assert_not_called()
        assert model.review(part,['迷失包×1','公'])==['公',PICKUP]
        assert model.review(part,[])==[PICKUP]
        assert model.review(part,[PICKUP])==[PICKUP]
        for prefix in ('[','（）','●'):
            read.return_value = prefix+PICKUP
            assert model.review(part,[])==[PICKUP]
        for prefix in ('任','交','0','2','/','?'):
            read.return_value = prefix+PICKUP
            assert not package_reward(model.review(part,[]) or [])
        for text in NEGATIVE[:8]+('遗失包裹×1','迷失包袋×1'):
            read.return_value = text.replace(' ','')
            checked = model.review(part,[PICKUP])
            assert checked and not package_reward(checked)
        read.return_value = '迷失包裹×10'
        assert model.review(part,[])==['迷失包裹×10']
        read.side_effect = [PICKUP,'迷失包裹×19']
        assert model.review(part,[])==['迷失包裹×19']
        read.side_effect = [PICKUP,'未获得迷失包裹×1']
        assert model.review(part,[PICKUP])==['未获得迷失包裹×1']
        read.side_effect = RuntimeError('模拟模型不可用')
        assert model.review(part,[]) is None and model.rec is None
    with patch('task_reader.ROOT',Path('outputs')/'missing'):
        assert ParcelReader.load() is None
    print('LP split quantities, conflicting text, partial row replacement and model fallback passed')


def scaled_edges(reader: Reader):
    # 弱描边缩至 70% 后，“未”和数量尾数会比同行笔画更暗。
    w,h = SIZES[2]
    face = 'outputs/font/SourceHanSansCN-Regular.otf'
    labels = ('未获得迷失包裹 ×1','未拾取迷失包裹 ×1','迷失包裹 ×10','迷失包裹 ×1/3')
    cases = [(label,face,21,(51,171),94,254,1,.7) for label in labels]
    cases += [('迷失包裹 ×19','Deng.ttf',23,(61,173),216,231,0,1.2),
              ('未获得迷失包裹 ×1',face,26,(87,28),45,235,0,.7),
              ('迷失包裹 ×1',face,21,(51,171),94,254,1,.7)]
    hits = [0]*len(cases)
    for seed in range(8):
        noise = np.random.default_rng(seed).integers(-30,30,(h//10,w//10),dtype=np.int16)
        for i,(label,path,size,pos,bg,fill,stroke,scale) in enumerate(cases):
            part = Image.fromarray((noise+bg).astype('uint8')).resize((w,h))
            ImageDraw.Draw(part).text(pos,label,font=ImageFont.truetype(path,size),fill=fill,
                                      stroke_width=stroke,stroke_fill=40)
            part = part.resize((round(w*scale),round(h*scale))).resize((w,h))
            reader.submit([Image.new('L',size,90) for size in SIZES[:2]]+[part],i)
            got,seq = reader.results.get(timeout=6)
            assert seq==i
            hits[i] += int(package_reward(got[2]))
    print('LP',reader.engine,'scaled prefix / suffix false',sum(hits[:-1]),'/ 48, correct',hits[-1],'/ 8')
    assert not any(hits[:-1]) and hits[-1]>=6


def replay(engine: str,n: int,negatives: int):
    spot = BY_ID['LP0707']
    pose = Fix(1374,1278,0,.71)  # LP0707 实测偏移
    tracker = Tracker(Planner(json.loads((BASE/'chests.json').read_text('utf8'))['points']).spots)
    reader = Reader(engine)
    try:
        until = time.monotonic()+10
        while reader.busy and not reader.failed and time.monotonic()<until:
            time.sleep(.01)
        assert reader.engine==engine and not reader.failed and not reader.busy and reader.parcel_ready
        times,counts = [],[]
        backgrounds = frames(True)
        for negative,total in ((False,n),(True,negatives)):
            hits = 0
            for i,part in enumerate(samples(total,negative)):
                if not negative and i<48 and engine=='Windows':
                    parts,_ = next(backgrounds)
                    # 保留四区的纹理和工作量，去掉与拾取无关的开锁提示。
                    parts[3] = parts[0].crop((0,0,*SIZES[3]))
                else:
                    parts = [Image.new('L',size,90) for size in SIZES]
                parts[2] = part
                reader.clear_cache()
                start = time.perf_counter()
                reader.submit(parts,i)
                got,seq = reader.results.get(timeout=6)
                if not negative and i<48:
                    times.append((time.perf_counter()-start)*1000)
                assert seq==i and reader.engine==engine
                tracker.reset()
                assert not tracker.feed([[],[],[],[]],pose,False,1.,set())
                event = tracker.feed(got,pose,False,1.3,set())
                assert not event or event[0]==spot
                assert bool(event)==package_reward(got[2]),(engine,negative,i)
                hits += bool(event)
                assert not tracker.feed(got,pose,False,1.6,set())
            counts.append(hits)
        latency = np.percentile(times[1:],[50,95,100])
        print('LP',engine,'atlas',counts[0],'/',n,'false',counts[1],'/',negatives,
              'warm median/p95/max ms',np.round(latency,1).tolist(),'first ms',round(times[0]))
        assert reader.parcel_ready and not counts[1] and counts[0]>=.85*n
        if engine=='Windows':
            assert latency[1]<200
        scaled_edges(reader)
    finally:
        reader.close()


if __name__=='__main__':
    guards()
    replay('Windows',160,300)
    replay('ONNX',160,300)
