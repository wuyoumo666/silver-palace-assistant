"""离线对比两条识别路径，无读屏、无个人样本。分别在独立进程测量。"""
from pathlib import Path
import json
import statistics
import subprocess
import sys
import time
import unicodedata

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import win32api
import win32process

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'outputs'))
from task_reader import Reader

SIZES = [(528,360),(760,380),(340,474),(325,218)]
SCENES = (
    (['市民差事 开箱快乐','观察四份快递包裹'],[],[],['开启宝箱']),
    ([],[],['反应釜晶体 ×10','盎司 ×2000','声望 ×20'],[]),
    ([],['任务完成','开箱快乐'],['声望 ×200'],[]),
    ([],['故障电网已关闭'],[],['撬锁']),
    ([],[],['反应釜晶体 ×5','盎司 ×1000','声望 ×10'],[]),
    ([],['密码正确'],[],['输入密码']),
    ([],[],['反应釜晶体 ×20','盎司 ×4000','声望 ×40'],[]),
    ([],[],[],[]),
)


def frames():
    rng = np.random.default_rng(820)
    for index,(bg,size) in enumerate(((45,28),(103,23),(202,26))):
        for scene in SCENES:
            parts = []
            for (w,h),lines in zip(SIZES,scene):
                if index:
                    noise = rng.integers(-35,36,(h//10,w//10),dtype=np.int16)
                    im = Image.fromarray((bg+noise).astype('uint8')).resize((w,h))
                else:
                    im = Image.new('L',(w,h),bg)
                draw = ImageDraw.Draw(im)
                face = ImageFont.truetype('msyh.ttc',size)
                left = int(rng.integers(8,74))
                y = int(rng.integers(6, h-52*max(len(lines),1)))
                for line in lines:
                    draw.text((left,y),line,font=face,fill=243,stroke_width=2 if index else 0,stroke_fill=29)
                    y += 51
                parts.append(im)
            yield parts,scene


def memory(pid=None):
    h = win32api.OpenProcess(0x410,False,pid) if pid else win32api.GetCurrentProcess()
    return win32process.GetProcessMemoryInfo(h)['WorkingSetSize']/1048576


def clean(line):
    return ''.join(unicodedata.normalize('NFKC',line).split()).replace('x','×').replace('X','×')


def measure(engine):
    samples = list(frames())
    baseline = memory()
    start = time.perf_counter()
    reader = Reader(engine)
    try:
        while reader.busy and not reader.failed and time.perf_counter()-start<12:
            time.sleep(.005)
        assert not reader.failed and reader.engine==engine,reader.engine
        if engine=='Windows':
            assert 'onnxruntime' not in sys.modules
        init = time.perf_counter()-start
        durations,ram,errors = [],[],[]
        correct = total = extra = 0
        for i,(parts,expected) in enumerate([samples[1],*samples]):
            before = time.perf_counter()
            reader.submit(parts,i)
            lines,meta = reader.results.get(timeout=8)
            assert meta==i and len(lines)==4
            ms = 1000*(time.perf_counter()-before)
            if i==0:
                cold = ms
                continue
            durations.append(ms)
            ram.append(memory()-baseline+(memory(reader.proc.pid) if reader.proc else 0))
            for j,(actual,want) in enumerate(zip(lines,expected)):
                got = [clean(v) for v in actual]
                total += len(want)
                for line in want:
                    if clean(line) in got:
                        correct += 1
                        got.remove(clean(line))
                    else:
                        errors.append((i,j,line,actual))
                if not want:
                    extra += len(got)
        print(json.dumps(dict(engine=engine,init_ms=round(init*1000),first_ms=round(cold),
              median_ms=round(statistics.median(durations),1),p95_ms=round(np.percentile(durations,95),1),
              extra_ram_mib=round(statistics.median(ram),1),peak_extra_mib=round(max(ram),1),
              exact=correct,total=total,empty_false_lines=extra,errors=errors),ensure_ascii=False))
    finally:
        reader.close()


if __name__=='__main__':
    if len(sys.argv)==2:
        measure(sys.argv[1])
    else:
        for choice in ['Windows','ONNX']:
            subprocess.run([sys.executable,'-B','-X','utf8',__file__,choice],check=True)
