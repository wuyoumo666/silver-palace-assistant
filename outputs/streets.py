"""主地图用低倍率底图，近景只保留当前位置周围的高清瓦片。"""
from collections.abc import Callable
from functools import lru_cache
from io import BytesIO
from zipfile import ZipFile
import math
from PIL import Image
from locator import BASE


@lru_cache(maxsize=1)
def tiles() -> ZipFile:
    return ZipFile(BASE/'streets_tiles.zip')


@lru_cache(maxsize=12)
def tile(x:int,y:int) -> Image.Image:
    with Image.open(BytesIO(tiles().read(f'{x}-{y}.webp'))) as im:
        return im.convert('RGB')


def close_tiles():
    if tiles.cache_info().currsize:
        tiles().close()
        tiles.cache_clear()
        tile.cache_clear()


class Streets:
    def __init__(self,city:Image.Image | Callable[[], Image.Image]):
        self._city = city

    @property
    def city(self) -> Image.Image:
        # 近景只读高清瓦片，远景或地图边缘才需要整张彩色底图。
        return self._city() if callable(self._city) else self._city

    def crop(self,box:tuple) -> Image.Image:
        l,t,r,b = box
        if r-l>1280 or b-t>1280:
            return self.city.crop((l//2,t//2,r//2,b//2))
        result = Image.new('RGB',(r-l,b-t))
        for x in range(max(0,l//256),min(24,(r+255)//256)):
            for y in range(max(0,t//256),min(16,(b+255)//256)):
                result.paste(tile(x,y),(256*x-l,256*y-t))
        return result

    @staticmethod
    def tile_box(size: tuple, data: tuple) -> tuple[int,int,int,int] | None:
        # 投影的四角确定要读取的像素范围。
        a,b,c,d,e,f,g,h = data
        w,height = size
        vertices = [(0,0),(w,0),(w,height),(0,height)]
        us = [(a*x+b*y+c)/(g*x+h*y+1) for x,y in vertices]
        vs = [(d*x+e*y+f)/(g*x+h*y+1) for x,y in vertices]
        l,t = math.floor(min(us))-2,math.floor(min(vs))-2
        r,bottom = math.ceil(max(us))+2,math.ceil(max(vs))+2
        if r-l>1100 or bottom-t>1100 or min(l,t)<0 or r>6144 or bottom>4096:
            return None
        return l,t,r,bottom

    def transform(self,size,method,data,resample,fillcolor):
        # 平移原点时保留透视分母。
        a,b,c,d,e,f,g,h = data
        box = self.tile_box(size,data)
        if box is None:
            im = self.city
            coeff = (a/2,b/2,c/2,d/2,e/2,f/2,g,h)
        else:
            l,t = box[:2]
            im = self.crop(box)
            coeff = (a-l*g,b-l*h,c-l,d-t*g,e-t*h,f-t,g,h)
        return im.transform(size,method,coeff,resample,fillcolor=fillcolor)
