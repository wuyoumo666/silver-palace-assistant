"""用本机样本重放界面缩放。只在内存里拼合模拟窗口。"""
import json
import time
import math
import sys
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw
sys.path.insert(0,'outputs')
from locator import BASE, Locator
from observations import Observer, HAS_TEMPLATES, ICON, icon_score
import capture
from observations import prompt_scale, reward_match, strip_tier
import numpy as np

SAMPLES = Path('work/reward_sample')
MINI = Image.open(SAMPLES/'11541_110107_1.png').convert('RGB')
PROMPT = Image.open(SAMPLES/'11541_110107_1_p.png').convert('RGB')
REWARD = Image.open(SAMPLES/'11770_110107_0_r.png').convert('RGB')
CITY = Image.open(BASE/'city.png')
POINTS = json.loads((BASE/'chests.json').read_text('utf8'))['points']


def replay():
    locator = Locator(CITY)
    observer = Observer(CITY,POINTS)
    def read(hwnd,pos,size,out,covers=()):
        x,y = pos
        assert 0<=x and 0<=y and x+size[0]<=width and y+size[1]<=height
        return screen.crop((x,y,x+size[0],y+size[1])).resize(out)

    def place(image,x,y,scale):
        size = round(image.width*scale),round(image.height*scale)
        screen.paste(image.resize(size),(round(x),round(y)))

    cases = 0
    for width,height in ((1280,720),(1600,900),(1920,1080),(2560,1440),(3840,2160),(3440,1440)):
        scale = min(width/1920,height/1080)
        left = (width-round(1920*scale))//2
        for percent in (100,85,115,90,110,80,120,95,105):
            screen = Image.new('RGB',(width,height),(60,60,60))
            unit = scale*percent/100
            place(MINI,left+95*unit,47*unit,unit)
            unit *= 1.2
            place(PROMPT,width/2+75*unit,height/2-51*unit,unit)
            with patch.object(capture,'game',return_value=(42,width,height,scale)), \
                    patch.object(capture,'read_region',read), patch('time.monotonic',return_value=cases*10+100):
                frame = capture.capture()
                locator.last = None
                fix = locator.locate(frame)
                assert fix and math.dist((fix.x,fix.y),(1376,532))<=2,(width,percent,fix)
                assert abs(capture._ratio-percent/100)<=.015
                prompt = capture.capture(True,True)
                observer.update(frame,fix,set(),[],prompt)
                assert observer.awaiting_reward(),(width,percent,fix,observer.prompt_ratio)
                assert observer.read_reward(capture.capture(reward=True,wide=True),True) is None
                place(REWARD,width-left-124*unit,height/2-210*unit,unit)
                reward = capture.capture(reward=True,wide=True)
                assert observer.read_reward(reward,False)==110107,(width,percent,observer.prompt_ratio)
                assert observer.read_reward(reward,False) is None
                cases += 1
    # 明亮街景与低分辨率边缘偏移。
    sample = Image.open('work/sample.webp').convert('RGB').crop((0,0,400,360))
    for width,height in ((1280,720),(1920,1080),(2560,1440),(3840,2160),(3440,1440)):
        scale = height/1080
        for percent in range(80,121,5):
            screen = Image.new('RGB',(width,height))
            left = (width-round(1920*scale))//2
            place(sample,left,0,scale*percent/100)
            with patch.object(capture,'read_region',read), patch('time.monotonic',return_value=width+10*percent):
                frame = capture.read_map(123,width,height)
                locator.last = None
                fix = locator.locate(frame)
                assert fix and math.dist((fix.x,fix.y),(2019,727))<=2,(width,percent,fix)
    print('PASS 45 bright background map crops')
    print('PASS',cases,'scaled windows, anchored crops, real position, delayed reward, no duplicate')


def simulate(im,s,r=1.,reward=False):
    (w,h)=im.size
    size=(86,475) if reward else (144,176)
    x,y=(150-124*s,252-210*s) if reward else (75*s-57,64-51*s)
    out=Image.new('L',tuple(round(i*r) for i in size),66)
    out.paste(im.resize((round(w*s*r),round(h*s*r))),(round(x*r),round(y*r)))
    return out.resize(size)


def tier_image(tier):
    m=np.array(REWARD.convert("L"))
    one=m[95:107,22:30].copy()
    two=m[165:177,22:30].copy()
    four=np.full((12,8),38,dtype=np.uint8)
    four[:8,:2]=four[:,5:7]=four[6:8,:]=245
    if tier==0: m[95:107,30:38]=50
    if tier==2: m[95:107,22:30]=two
    if tier!=1:
        for y in [130,235]:
            m[y:y+12,22:30]=one if tier==0 else four
    return Image.fromarray(m)


def neighbors():
    # 三种品质共享交互区。只有精工来自奖励实录，另两种按数字位置合成。
    observer = Observer(CITY,[[n,0,0,n,0,0] for n in (0,1,2)])
    counts = [0,0,0]
    for tier in range(3):
        strip = tier_image(tier)
        # 交换盎司与第二个 ×2，只给实测珍藏档增加这一种排版。
        alternate = strip.copy()
        alternate.paste(strip.crop((0,198,42,214)),(0,128))
        alternate.paste(strip.crop((0,128,42,144)),(0,198))
        assert strip_tier(strip)==tier
        assert strip_tier(alternate)==(2 if tier==2 else None)
        for r in (.8,1.,1.2,1.6,2.4):
            for i in range(80,121,5):
                prompt = simulate(PROMPT.convert('L'),i/100,r)
                ratio = prompt_scale(prompt)
                assert ratio is not None
                observer.prompt_ratio = ratio
                observer.arm(0,time.monotonic())
                observer.candidates = (0,1,2)
                reward = simulate(strip,i/100,r,True)
                found = observer.read_reward(reward,False)
                assert found in (tier,None),(tier,found,r,i)
                counts[tier] += int(found==tier)
    assert min(counts)>=43,counts
    print('PASS adjacent tiers, correct out of 45 each',counts)


def negatives():
    for n in (20,21,25,29,30):
        crop = Image.new('RGB',(35,35),(61,60,57))
        icon = ICON.resize((n,n))
        crop.paste(icon,((35-n)//2+2,(35-n)//2),icon)
        assert icon_score(np.array(crop.convert('L'),'f')) > .73
    for ratio in (.8,1.,1.2):
        for path in SAMPLES.glob('*_0_p.png'):
            assert prompt_scale(simulate(Image.open(path).convert('L'),ratio)) is None
        for box in ((0,148,42,184),(0,195,42,228),(0,0,42,160)):
            damage = REWARD.convert('L')
            ImageDraw.Draw(damage).rectangle(box,fill=0)
            assert reward_match(simulate(damage,ratio,1.2,True),ratio) is None
        duplicate = Observer(CITY,[[n,0,0,1,0,0] for n in (1,2)])
        duplicate.prompt_ratio = ratio
        duplicate.arm(1,time.monotonic())
        duplicate.candidates = (1,2)
        assert duplicate.read_reward(simulate(REWARD.convert('L'),ratio,1.,True),False) is None
    print('PASS shifted icons, no prompt, incomplete rewards and same-tier ambiguity')


if __name__=='__main__':
    assert HAS_TEMPLATES
    replay()
    neighbors()
    negatives()
