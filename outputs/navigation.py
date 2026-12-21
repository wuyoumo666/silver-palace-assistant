import math
from PIL import Image
from locator import Fix, BASE
import json
from functools import lru_cache

# 根据同一个任务在四个位置的画面读数估算。距离只计算水平投影。
METRES = .75


@lru_cache(maxsize=1)
def regions() -> dict[str,list[list[float]]]:
    return json.loads((BASE/'districts.json').read_text('utf8'))['regions']


@lru_cache(maxsize=128)
def district(x:int,y:int) -> str:
    name = inside_region(x,y)
    if name:
        return name
    # 边界线之间偶有小缝隙，只采用周围约 4.5 米内唯一可确认的区域。
    names = {inside_region(x+i,y+j) for i,j in ((6,0),(-6,0),(0,6),(0,-6),(4,4),(-4,4),(4,-4),(-4,-4))}
    names.discard('')
    return names.pop() if len(names)==1 else ''


def inside_region(x:int,y:int) -> str:
    for name,points in regions().items():
        inside = False
        a,b = points[-1]
        for c,d in points:
            if (b>y)!=(d>y) and x<(c-a)*(y-b)/(d-b)+a:
                inside = not inside
            a,b = c,d
        if inside:
            return name
    return ''


def live_layout(w: int, h: int) -> tuple[float,int,int]:
    # 图册在交互提示右侧、奖励数量左侧，两端各留 10 个界面单位。
    unit = min(w/1600,h/900)
    scale = min(2.0,h/760,(w/2 - 307*unit)/618)
    return scale,round(w-134*unit)-round(618*scale),round(75*scale)


def distance(d: float) -> str:
    return '近在身边' if d < 2 else f'约{max(1, round(d * METRES))}米'


class View:
    def __init__(self, fix: Fix, nearest: float, perspective: bool):
        self.fix = fix
        self.zoom = min(6, 65 / max(1, nearest))
        self.slope = .0035 if perspective else 0
        self.tilt = .78 if perspective else 1

    def project(self, dx: float, dy: float) -> tuple[float, float] | None:
        denom = 1 - self.slope * self.zoom * dy
        if denom < .1:
            return None
        x = 137 + dx * self.zoom / denom
        y = 190 + dy * self.zoom * self.tilt / denom
        if 15 <= x <= 259 and 83 <= y <= 286:
            return x, y
        return None

    def background(self, image: Image.Image, width: int, height: int) -> Image.Image:
        # 反向投影，把小窗里的像素还原成高清底图坐标。
        angle = math.radians(self.fix.angle)
        c, s = math.cos(angle), math.sin(angle)
        k = 2 / self.zoom
        sx, sy = 254/width, 216/height/self.tilt
        x, y = -127, -114/self.tilt
        den = 1 + self.slope*y
        u, v = 2*self.fix.x, 2*self.fix.y
        coeff = (k*c*sx, (u*self.slope+k*s)*sy, u*den+k*(c*x+s*y),
                 -k*s*sx, (v*self.slope+k*c)*sy, v*den+k*(c*y-s*x),
                 0, self.slope*sy)
        return image.transform((width,height), Image.Transform.PERSPECTIVE,
                               tuple(n/den for n in coeff), Image.Resampling.BILINEAR,
                               fillcolor='#182431')


def badge(x: float, y: float, used: list[tuple[float,float]]) -> tuple[float,float]:
    # 编号避让玩家和其他编号，标线起点始终是宝箱的实际落点。
    for radius in (28, 43, 60):
        for angle in (0,-45,45,90,-90,135,-135,180):
            a = math.radians(angle)
            tx, ty = x + radius*math.sin(a), y - radius*math.cos(a)
            if not (24 <= tx <= 250 and 90 <= ty <= 277):
                continue
            if all(math.hypot(tx-u,ty-v)>24 for u,v in used):
                return tx,ty
    return x,y
