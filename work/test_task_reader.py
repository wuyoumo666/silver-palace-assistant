"""在内存中生成不同区域的中文提示，调用 Windows 自带识别，不读屏。"""
import sys,time,json
from PIL import Image,ImageDraw,ImageFont
sys.path.insert(0,'outputs')
from task_reader import Reader
from task_tracker import Tracker,clean
from explore import Planner
from locator import Fix,BASE
from quests import QIDS
from atlas_data import BY_ID

def sample(size,lines):
    im=Image.new('L',size,45)
    d=ImageDraw.Draw(im)
    for i,txt in enumerate(lines):
        d.text((12,15+54*i),txt,fill=242,font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',28))
    return im

def run(left,banner,right):
    parts=[sample(size,txt) for size,txt in zip([(528,360),(760,380),(340,474)],(left,banner,right))]
    rd.submit(parts,7)
    result,meta=rd.results.get(timeout=10)
    assert meta==7
    print([' '.join(map(clean,l)) for l in result])
    return result

if __name__=='__main__':
    t=Tracker(Planner(json.loads((BASE/'chests.json').read_text('utf8'))['points']).spots)
    rd=Reader('Windows')
    try:
        start=time.monotonic()
        while rd.busy and not rd.failed and time.monotonic()-start<10:time.sleep(.02)
        assert not rd.failed and not rd.busy
        n=QIDS['ER0801']
        pose=Fix(1248,1691,288,.66)
        x=run(['市民差事  开箱快乐','观察四份快递包裹'],[],['声望 ×200'])
        assert not any(t.feed(x,pose,False,k,set()) for k in [1,1.5])
        assert (t.current,t.step)==(n,2),(t.current,t.step)
        y=run([],['任务完成','开箱快乐'],['反应釜晶体 ×20'])
        assert t.feed(y,pose,False,2,set())[0]==n
        z=run([],['故障电网已关闭'],[])
        assert not t.feed(z,pose,False,3,set())
        assert t.feed(z,pose,False,3.5,set())[0]==BY_ID['PG1003']
        print('PASS Windows OCR through three regions and recognition, elapsed',round(time.monotonic()-start,2))
    finally:
        proc=rd.proc
        rd.close()
        if proc:proc.wait(timeout=4)
