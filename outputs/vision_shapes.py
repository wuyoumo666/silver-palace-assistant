"""用系统字体和基本图形在内存生成匹配参考，无需用户截图。"""
import os
from ui_font import FALLBACK
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def font(name: str):
    return ImageFont.truetype(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/name),72)


def glyph(text: str, name: str, size: tuple[int,int]) -> Image.Image:
    canvas = Image.new('L',(360,100))
    ImageDraw.Draw(canvas).text((6,3),text,255,font=font(name))
    return canvas.crop(canvas.getbbox()).resize(size,Image.Resampling.LANCZOS)


def button() -> Image.Image | None:
    for name in ('simsun.ttc','simhei.ttf','msyh.ttc',str(FALLBACK)):
        try:
            im = Image.new('L',(72,22))
            im.paste(glyph('开启宝箱',name,(67,16)),(3,3))
            return im
        except OSError:
            continue
    return None


def rewards() -> tuple[Image.Image,list[Image.Image]]:
    name = 'times.ttf'
    nums = []
    for n,width in enumerate((8,5)):
        digit = Image.new('L',(8,12))
        digit.paste(glyph(str(n),name,(width,12)),((8-width)//2,0))
        nums.append(digit)
    row = Image.new('L',(22,16))
    row.paste(glyph('x','timesbd.ttf',(9,9)),(2,5))
    row.paste(glyph('2','timesbd.ttf',(7,12)),(13,2))
    # 数字二的上弧与斜笔在缩小时容易断开，先高分辨率绘制再缩小。
    two = Image.new('L',(64,96))
    pen = ImageDraw.Draw(two)
    pen.arc((1,1,55,55),186,380,fill=255,width=10)
    pen.ellipse((38,14,55,48),fill=255)
    pen.line([(46,41),(37,57),(4,89)],fill=255,width=9)
    pen.polygon([(3,91),(10,82),(53,82),(59,76),(55,94),(3,94)],fill=255)
    return row,[nums[1],two.resize((8,12),Image.Resampling.LANCZOS),nums[0]]


def marker() -> Image.Image:
    image = Image.new('RGBA',(25,25))
    draw = ImageDraw.Draw(image)
    draw.polygon([(12,0),(24,11),(12,23),(0,11)],fill='#444444')
    draw.rounded_rectangle((3,3,20,16),radius=2,fill='#505050')
    draw.rectangle((5,5,18,14),fill='#efefef')
    for x in (7,12,16):
        draw.line((x,5,x,14),fill='#969696')
    draw.line((5,11,18,11),fill='#888888')
    draw.rectangle((10,10,13,12),fill='#eeeeee')
    return image
