"""实景只用本地已有的图鉴参考照和内存构造的反例，不访问前台窗口。"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0,'outputs')
from observations import glow_visible


def stripe(x: int,width: int,color: tuple[int,int,int],height: int=78) -> Image.Image:
    scene = Image.new('RGB',(262,185),(65,65,65))
    draw = ImageDraw.Draw(scene)
    draw.rectangle((x,55,x+width-1,55+height-1),fill=color)
    return scene


def controls():
    assert not glow_visible(Image.new('RGB',(262,185),(224,224,224)))
    assert not glow_visible(stripe(123,16,(240,240,240)))
    assert not glow_visible(stripe(18,4,(238,238,238)))
    assert not glow_visible(stripe(228,5,(182,182,182)))
    assert not glow_visible(stripe(129,3,(247,224,130),7))
    assert glow_visible(stripe(129,3,(240,240,240)))
    assert glow_visible(stripe(128,3,(225,175,83),13))
    assert glow_visible(stripe(18,5,(138,209,246)))
    light = stripe(26,5,(174,174,174))
    for y in range(60,120,3):
        ImageDraw.Draw(light).line((26,y,30,y),fill=(225,225,225))
    assert glow_visible(light)
    print('PASS flat wall and lamp controls, short gold, cyan, central white and white sparkles')


def reference_photos():
    tested = protected = 0
    for path in Path('outputs/atlas').glob('*.webp'):
        if not path.stem.startswith(('BC','FC','LC')):
            continue
        with Image.open(path) as src:
            box = tuple(round(src.size[i%2]*v) for i,v in enumerate((.29,.26,.71,.74)))
            frame = src.crop(box).resize((262,185))
        tested += 1
        light = np.asarray(frame.convert('L'),np.int16)
        mid = light[:,10:-10]
        prominent = (mid>145) & (mid-light[:,:-20]>25) & (mid-light[:,20:]>25)
        bands = np.lib.stride_tricks.sliding_window_view(prominent,(13,3))
        # 参考照可能并未在中央显示箱子。逐张检查原有防误消能力是否保留。
        if (bands.sum(axis=(-2,-1))>=27).any():
            assert glow_visible(frame),path.stem
            protected += 1
    if tested:
        print('PASS atlas reference crops',tested,'previously blocked',protected)
    else:
        print('SKIP no local atlas photos')


if __name__=='__main__':
    controls()
    reference_photos()
