"""内存生成暗底、白墙和街景纹理上的细字，校验 Windows OCR 返回的有效证据。"""
import sys
import time
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0,'outputs')
from benchmark_ocr import SIZES
from task_reader import BRIGHT_INK, Reader, RegionCache, enhance, extreme3, review_hud
from task_tracker import CHEST_ACTION, CODE_ACTION, LOCK_ACTION, PRECIOUS, chest_loot, clean, package_reward

ACTIONS = (('撬锁',LOCK_ACTION),('输入密码',CODE_ACTION),('开启宝箱',CHEST_ACTION),('打开保险箱',LOCK_ACTION))
ROWS = ['反应釜晶体 ×20','盎司 ×4000','声望 ×40','迷失包裹 ×1']


def frames(textured: bool):
    rng = np.random.default_rng(831)
    for level in ((145,185,208,225) if textured else (45,170,195,213,225,235)):
        for stroke in range(3 if textured else 2):
            for j,(button,pattern) in enumerate(ACTIONS):
                font = ImageFont.truetype('msyh.ttc',17+2*j+int(textured))
                parts = []
                for (w,h),labels in zip(SIZES,([],[],ROWS,[button])):
                    if textured:
                        noise = rng.integers(-17,18,(h//12,w//12),dtype=np.int16)
                        im = Image.fromarray((level+noise).astype('uint8')).resize((w,h))
                    else:
                        im = Image.new('L',(w,h),level)
                    draw = ImageDraw.Draw(im)
                    for k,label in enumerate(labels):
                        draw.text((64,50+k*42),label,font=font,fill=246 if textured else 251,
                                  stroke_width=stroke,stroke_fill=75)
                    parts.append(im)
                yield parts,pattern


def bright_filter():
    light,floor = np.indices((256,256),dtype=np.float32)
    ink = (light-floor-2)*306/np.maximum(10,245-floor)
    ink = np.minimum(ink,(light-110)*2)
    assert np.array_equal(BRIGHT_INK,(255-np.clip(ink,0,255)).astype('uint8'))
    rng = np.random.default_rng(28)
    for shape in ((1,1),(1,12),(17,1),(2,2),(33,91),(380,760)):
        pixels = rng.integers(0,256,shape,dtype=np.uint8)
        part = Image.fromarray(pixels)
        for op,ref in ((np.minimum,ImageFilter.MinFilter(3)),(np.maximum,ImageFilter.MaxFilter(3))):
            assert np.array_equal(extreme3(pixels,op),np.asarray(part.filter(ref)))
    print('PASS all 65536 brightness pairs and 3x3 filters including edges')


def controls():
    cache = RegionCache()
    parts = [Image.new('L',size,230) for size in SIZES]
    skip,thumbs = cache.check(parts,1.)
    cache.merge(parts,[[],[],[],[]],skip,thumbs,1.)
    for part in parts[1:]:
        part.putpixel((10,5),236)
    assert cache.check(parts,1.1)[0]=={0}
    for level in (20,200,232):
        part = Image.new('L',SIZES[3],level)
        assert enhance(part,2.2).getextrema()==(255,255)
        ImageDraw.Draw(part).text((40,80),'输入密码',font=ImageFont.truetype('msyh.ttc',18),fill=249)
        ink = enhance(part,2.2)
        assert ink.size==(715,480) and ink.getextrema()[0]<100
    with patch('task_reader.read_lines',return_value=['迷失包裹×1']) as retry:
        for row in ('任务交付迷失包裹×1','迷失包裹1/3','迷失包裹×10','迷失包装x1','迷失包1／1','迷失包1%'):
            assert review_hud(None,2,part,ink,[row])==[row]
        assert review_hud(None,3,part,ink,['撬锁失败'])==['撬锁失败']
        retry.assert_not_called()
        assert review_hud(None,2,part,ink,['迷失包×1'])==['迷失包裹×1']
    for conflict in ('迷失包裹1/3','迷失包盅x10','交付迷失包1','迷失包1℃'):
        with patch('task_reader.read_lines',return_value=[conflict]) as retry:
            assert not package_reward(review_hud(None,2,part,ink,['迷失包裹×1']))
            retry.assert_called_once()
    print('PASS flat blank, bright strokes, withheld retry for progress, negative prompt and wrong quantity')


def measure(reader: Reader,textured: bool):
    hits = np.zeros(3,dtype=int)
    times = []
    for seq,(parts,pattern) in enumerate(frames(textured)):
        reader.clear_cache()
        before = time.perf_counter()
        reader.submit(parts,seq)
        got,meta = reader.results.get(timeout=5)
        assert meta==seq and reader.engine=='Windows'
        times.append((time.perf_counter()-before)*1000)
        prompt = clean(''.join(got[3]))
        hits += (bool(pattern.search(prompt)),chest_loot(got[2])==PRECIOUS,package_reward(got[2]))
        assert not any(pattern.search(clean(''.join(got[k]))) for k in (0,1))
    latency = np.percentile(times[1:],[50,95,100])
    label = 'texture' if textured else 'plain'
    print(label,'48 frames, action / exact LC / package',hits.tolist(),
          'warm median/p95/max ms',np.round(latency,1).tolist(),'first ms',round(times[0]))
    assert all(hits>=([30,20,5] if textured else [35,25,23]))
    assert latency[1]<200


def parcels(reader: Reader,textured: bool):
    # 单行物品与多行奖励的分行结果不同，尤其注意被漏掉的 0 和分母。
    backgrounds = (145,185,208,225) if textured else (45,170,195,213,225,235)
    labels = (ROWS[-1],'迷失包装 ×1','迷失包裹 ×10','迷失包裹 ×11',
              '交付迷失包裹 1/3','迷失包裹1/3','任务 迷失包裹 ×1')
    w,h = SIZES[2]
    parts = [Image.new('L',size,90) for size in SIZES]
    rng = np.random.default_rng(831)
    hits = [0]*len(labels)
    for level in backgrounds:
        for stroke in range(3 if textured else 2):
            for j in range(4):
                base = Image.new('L',(w,h),level)
                if textured:
                    noise = rng.integers(-17,18,(h//12,w//12),dtype=np.int16)
                    base = Image.fromarray((level+noise).astype('uint8')).resize((w,h))
                font = ImageFont.truetype('msyh.ttc',17+2*j+int(textured))
                for index,label in enumerate(labels):
                    parts[2] = base.copy()
                    ImageDraw.Draw(parts[2]).text((64,50+(j+stroke)*42),label,font=font,
                                                  fill=246 if textured else 251,stroke_width=stroke,stroke_fill=75)
                    reader.submit(parts.copy(),index)
                    got,meta = reader.results.get(timeout=5)
                    assert meta==index and reader.engine=='Windows'
                    hits[index] += int(package_reward(got[2]))
    minimum = 45 if reader.parcel_ready else 18 if textured else 24
    assert hits[0]>=minimum and not any(hits[1:]),hits
    print('PASS single package on', 'texture' if textured else 'plain',hits[0],'/48, false positives 0/288')


if __name__=='__main__':
    bright_filter()
    controls()
    reader = Reader('Windows')
    try:
        until = time.monotonic()+10
        while reader.busy and not reader.failed and time.monotonic()<until:
            time.sleep(.01)
        assert reader.engine=='Windows' and not reader.failed
        measure(reader,False)
        measure(reader,True)
        parcels(reader,False)
        parcels(reader,True)
        print('PASS four-region offline Windows OCR')
    finally:
        reader.close()
