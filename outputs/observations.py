import json
import math
import time
from dataclasses import dataclass
import numpy as np
from PIL import Image, ImageFilter
from locator import ROOT, Fix, RADIUS, nearby
from task_tracker import CHEST_WAIT, MERGE_WINDOW, PROMPT_RADIUS

# 地图坐标单位。能在远处看见一只图标，不代表所有箱子在该距离都已显示。
MIN_PASS_DIST, MAX_PASS_DIST = 10, 19.5
PASS_APPROACH_DIST = 26

HAS_TEMPLATES = all((ROOT/file).is_file() for file in ('chest.png','prompt.png','reward.png','reward_digits.json'))
tip = None
if HAS_TEMPLATES:
    ICON = Image.open(ROOT / 'chest.png')
    PROMPT = np.asarray(Image.open(ROOT / 'prompt.png'), np.float32)
    REWARD = np.asarray(Image.open(ROOT / 'reward.png'), np.float32)
    raw_digits = np.array(json.loads((ROOT/'reward_digits.json').read_text('utf8')),np.float32)
    raw_digits = np.maximum(raw_digits-145,0)
else:
    from vision_shapes import button, marker, rewards
    ICON = marker()
    tip = button()
    try:
        row, digits = rewards()
        REWARD = np.asarray(row,np.float32)
        raw_digits = np.asarray(digits,np.float32)
    except OSError:
        tip = None
    if tip is not None:
        PROMPT = np.asarray(tip.filter(ImageFilter.GaussianBlur(.8)),np.float32)

HAS_VISION = HAS_TEMPLATES or tip is not None
if HAS_VISION:
    WEIGHT = np.asarray(ICON.getchannel('A'), np.float32) / 255
    WEIGHT /= WEIGHT.sum()
    icon_gray = ICON.convert('L')
    if not HAS_TEMPLATES:
        icon_gray = icon_gray.filter(ImageFilter.GaussianBlur(.65))
    TEMPLATE = np.asarray(icon_gray, np.float32)
    TEMPLATE = TEMPLATE - (WEIGHT * TEMPLATE).sum()
    TEMPLATE /= np.sqrt((WEIGHT * TEMPLATE**2).sum())
    PROMPT = PROMPT - PROMPT.mean()
    PROMPT /= np.linalg.norm(PROMPT)
    DIGITS = raw_digits / np.linalg.norm(raw_digits,axis=(1,2))[:,None,None]
    # 模拟低分辨率放大后的笔画，沿用原来的置信度门槛。
    soft = DIGITS
    for axis in (1,2):
        pads = [(0,0)]*3
        pads[axis] = (1,1)
        views = np.lib.stride_tricks.sliding_window_view(np.pad(soft,pads),3,axis=axis)
        soft = views @ np.array([.2,.6,.2],np.float32)
    SOFT_DIGITS = soft / np.linalg.norm(soft,axis=(1,2))[:,None,None]


def calibrated_patch(image: Image.Image, ratio: float, reward: bool) -> Image.Image:
    # 实时画面从界面锚点反算裁切框。旧版回放只有标准小图，保留其中心。
    w,h = (42,395) if reward else (88,142)
    if image.size == (w,h):
        if ratio == 1:
            return image
        x,y = (1-ratio)*w/2,(1-ratio)*h/2
    elif reward:
        x,y = 150-124*ratio,252-210*ratio
    else:
        x,y = 75*ratio-57,64-51*ratio
    if x>=0 and y>=0 and x+w*ratio<=image.width and y+h*ratio<=image.height:
        return image.resize((w,h),box=(x,y,x+w*ratio,y+h*ratio))
    return image.transform((w,h),Image.Transform.AFFINE,(ratio,0,x,0,ratio,y),Image.Resampling.BICUBIC)


def prompt_score(image: Image.Image) -> float:
    if not HAS_TEMPLATES:
        image = image.filter(ImageFilter.GaussianBlur(.8))
    gray = np.asarray(image, np.float32)[:, 4:84]
    views = np.lib.stride_tricks.sliding_window_view(gray, PROMPT.shape)
    corr = np.einsum('ijkl,kl->ij', views, PROMPT)
    i, j = np.unravel_index(corr.argmax(), corr.shape)
    patch = views[i,j]
    return float(corr[i,j] / max(1050, np.linalg.norm(patch-patch.mean())))


def prompt_scale(image: Image.Image, preferred: float = 1.) -> float | None:
    if not HAS_VISION or image.size not in ((88,142),(144,176)):
        return None
    gray = image.convert('L')
    best, scale = 0., preferred
    for ratio in dict.fromkeys([preferred, 1., *(i/40 for i in range(32,49))]):
        score = prompt_score(calibrated_patch(gray,ratio,False))
        if score > .92:
            return ratio
        if score > best:
            best, scale = score, ratio
    if best > .65:
        for ratio in (scale-.0125,scale+.0125):
            if .8 <= ratio <= 1.2:
                score = prompt_score(calibrated_patch(gray,ratio,False))
                if score > best:
                    best, scale = score, ratio
    return scale if best > .77 else None


def opening_prompt(image: Image.Image) -> bool:
    return prompt_scale(image) is not None


def reward_rows(gray: np.ndarray, template: np.ndarray) -> np.ndarray:
    target = template - template.mean()
    target /= np.linalg.norm(target)
    patches = np.lib.stride_tricks.sliding_window_view(gray, target.shape)
    corr = np.einsum('ijkl,kl->ij', patches, target)
    power = np.einsum('ijkl,ijkl->ij', patches, patches)
    power -= patches.sum((-1,-2))**2 / target.size
    return corr / np.sqrt(np.maximum(power, target.size * 27**2))


def reward_match(image: Image.Image, ratio: float = 1.) -> tuple[int,int,np.ndarray] | None:
    if not HAS_VISION or image.size not in ((42,395),(86,475)):
        return None
    gray = np.asarray(calibrated_patch(image.convert('L'),ratio,True),np.float32)
    pairs = reward_rows(gray, REWARD)
    hits = np.argwhere(pairs > .70)
    if not len(hits):
        return None
    marks = reward_rows(gray, REWARD[:, :12])
    alternate = None
    for y,x in sorted(hits,key=lambda hit:-pairs[tuple(hit)]):
        if y < 70 or y+71 >= len(pairs):
            continue
        upper = marks[y-35:y-33, x].max()
        lower = marks[y+69:y+72, x].max()
        if min(upper,lower,marks[y-70:y-68,x].max()) <= .60:
            continue
        match = int(y),int(x),gray
        if pairs[y+34:y+37, x].max() >= .68:
            return match
        # 两行 ×2 也可能在第 2、3 行。保留旧排列优先，只有数字确认为珍藏档才认新排列。
        if (alternate is None and pairs[y-36:y-33,x].max()>=.68
                and marks[y+34:y+37,x].max()>.60 and reward_tier(match)==2):
            alternate = match
    return alternate


def glow_visible(scene: Image.Image) -> bool:
    light = np.asarray(scene.convert('L'),np.int16)
    mid = light[:,10:-10]
    prominent = (mid>145) & (mid-light[:,:-20]>25) & (mid-light[:,20:]>25)
    def count(mask: np.ndarray) -> np.ndarray:
        # 同一块 13×3 亮带内核对色彩和亮度起伏，避免被远处的其他亮点干扰。
        a = np.pad(mask,((1,0),(1,0))).cumsum(0,dtype=np.int32).cumsum(1,dtype=np.int32)
        return a[13:,3:]-a[:-13,3:]-a[13:,:-3]+a[:-13,:-3]
    bands = count(prominent)>=27
    if not bands.any():
        return False
    # 远处金色光柱可能只露出很短的一截。白光周围通常有光晕或星点。
    r,g,b = np.asarray(scene.convert('RGB'),np.int16)[:,10:-10].transpose(2,0,1)
    colored = ((r-b>=24)&(g-b>=10)) | ((b-r>=18)&(g-r>=12))
    flecks = np.abs(np.diff(mid,axis=0,prepend=mid[:1]))>=6
    if (bands & ((count(prominent & colored)>=9) | (count(prominent & flecks)>=6))).any():
        return True
    # 对平直、无色的亮带，仍保留中央细白光，排除宽墙面反光及两侧灯柱。
    narrow = prominent & (mid>185) & (mid-light[:,4:-16]>20) & (mid-light[:,16:-4]>20)
    margin = scene.width//7
    return bool((bands & (count(narrow)>=20))[:,margin:-margin].any())


def opening_effect(scene: Image.Image | None) -> bool:
    """开箱后白色亮边上方有橙色火花。此特征只能辅助已匹配的五行奖励。"""
    if scene is None:
        return False
    rgb = np.asarray(scene.convert('RGB'),np.int16)
    r,g,b = rgb.transpose(2,0,1)
    sparks = (r>150) & (r-g>22) & (g-b>12) & (g>82)
    rim = (b>205) & (g>188) & (r>170) & (b>=r-8)
    if sparks.sum()<8 or rim.sum()<15:
        return False
    # 在同一局部找分散的火花和下方横向亮边，过滤单个灯牌或平铺的高光。
    for y in range(8,scene.height-24,12):
        for x in range(0,scene.width-64,32):
            flecks = sparks[y:y+24,x:x+64]
            if 8<=flecks.sum()<=220 and flecks.any(axis=0).sum()>=7:
                edge = rim[y+14:y+38,x:x+64]
                if 15<=edge.sum()<=320 and edge.any(axis=0).sum()>=12:
                    return True
    return False


def strip_tier(region: Image.Image) -> int | None:
    # 优先用实录验证过的原始数字条，界面缩放不同时也可复用文字识别区域。
    if not HAS_VISION or region.size not in ((340,474),(42,395)):
        return None
    strip = region if region.size==(42,395) else region.crop((255,3,306,477)).resize((42,395))
    match = reward_match(strip)
    return reward_tier(match) if match is not None else None


def chest_reward(image: Image.Image) -> bool:
    return reward_match(image) is not None


def reward_tier(match: tuple[int,int,np.ndarray]) -> int | None:
    # 两种排列都以第 3 行 ×2 为中心。盎司比 ×2 多出紧跟首位数字的 0。
    y,x,gray = match
    if y < 70 or x+30 > gray.shape[1] or y+85 > gray.shape[0]:
        return None
    def glyph(row: int, col: int) -> np.ndarray:
        a = np.maximum(gray[row+2:row+14,col:col+8]-145,0)
        return a / max(160,float(np.linalg.norm(a)))
    def four(row: int) -> bool:
        # 宋体 4 的竖画很像 1。另核对左侧横画与下方空白，不能仅凭两行首位相似。
        digit = gray[row+2:row+14,x+11:x+20]
        return (digit[7:9,1:4].mean()-digit[9:11,1:4].mean()>55
                and digit[1:11,4:].mean(axis=0).max()>155)
    first,coins,rep = [y-70,y-35,y+70]
    one,two,zero = range(3)
    def score(row: int, digit: int, pos: int = 13) -> float:
        crop = np.maximum(gray[row+1:row+15,x+pos-1:x+pos+9]-125,0)
        windows = np.lib.stride_tricks.sliding_window_view(crop,(12,8))
        if not HAS_TEMPLATES and digit!=zero:
            # 小字偏移半个像素也会改变笔画。比较相邻像素合计，仍要求笔画有足够亮度。
            def pooled(a):
                return (a[...,1:,1:]+a[...,:-1,1:]+a[...,1:,:-1]+a[...,:-1,:-1])*.25
            w = pooled(windows)
            ref = pooled(DIGITS[digit])
            return float((np.einsum('ijkl,kl->ij',w,ref)/np.linalg.norm(ref)/np.maximum(140,np.linalg.norm(w,axis=(-2,-1)))).max())
        norm = np.maximum(160,np.linalg.norm(windows,axis=(-2,-1)))
        return max(float((np.einsum('ijkl,kl->ij',windows,digit_map[digit])/norm).max())
                   for digit_map in (DIGITS,SOFT_DIGITS))
    if score(rep,zero,21) < .74:
        return None
    alternate = score(coins,zero,21)<.74
    if alternate:
        coins = y+35
        if score(coins,zero,21)<.74:
            return None
    elif min(score(coins,one),score(rep,one)) > .86 and score(first,zero,21)<.68:
        return 0
    if score(first,zero,21) < .74:
        return None
    if not alternate and min(score(first,one),score(coins,two),score(rep,two)) > .85:
        return 1
    same = float((glyph(coins,x+13)*glyph(rep,x+13)).sum())
    if score(first,two)>.86 and same>.85:
        if (not alternate and max(score(coins,one),score(coins,two))<.80) or (four(coins) and four(rep)):
            return 2
    return None


def icon_score(crop: np.ndarray) -> float:
    if not HAS_TEMPLATES:
        # 平滑绘制轮廓与实机图标的边缘差异，保留同一判定门槛。
        image = Image.fromarray(crop.astype('uint8')).filter(ImageFilter.GaussianBlur(.65))
        crop = np.asarray(image,np.float32)
    score = icon_match(crop)
    if .48 < score <= .73:
        # 小地图本身已按亮边归一化，仅在图标大小仍有偏差时补查。
        frame = Image.fromarray(crop)
        for side in ((42,30) if HAS_TEMPLATES else (42,30,27)):
            score = max(score,icon_match(np.asarray(frame.resize((side,side)))))
    return score


def icon_match(crop: np.ndarray) -> float:
    # 地图定位有一两像素误差，在预计位置周围搜索图标。
    samples = np.lib.stride_tricks.sliding_window_view(crop, (25, 25))
    samples = samples - (samples * WEIGHT).sum((-1, -2), keepdims=True)
    std = np.sqrt((samples**2 * WEIGHT).sum((-1, -2)))
    score = (samples * (TEMPLATE * WEIGHT)).sum((-1, -2)) / np.maximum(std, 28)
    return float(score.max())


def clear_ground(patch: np.ndarray, base: np.ndarray, mask: np.ndarray | None = None) -> bool:
    # 空位必须看得到原来的路面或屋顶。扣除小幅整体亮度偏移以兼容昼夜/光影变化，被箭头或图标遮挡时不作判断。
    if mask is not None and int(mask.sum()) < 188:
        return False
    center = patch[9:26, 9:26]
    views = np.lib.stride_tricks.sliding_window_view(base, center.shape)

    def matches(delta: np.ndarray) -> bool:
        pixels = delta[...,mask] if mask is not None else delta.reshape(*delta.shape[:-2],-1)
        bias = np.clip(np.median(pixels, axis=-1, keepdims=True), -16, 16)
        diff = np.abs(pixels - bias)
        return bool(((diff.mean(-1) < 13) & ((diff > 38).mean(-1) < .055)).any())

    # 定位准确时先试正中一块，未命中再按原范围搜索全部偏移。
    middle = views[views.shape[0]//2,views.shape[1]//2]
    return matches(middle-center) or matches(views-center)


# 小地图中央约 13 像素会被角色箭头遮住，不能用这部分判断宝箱消失。
GRID_Y, GRID_X = np.ogrid[-31.5:32,-31.5:32]
EXPOSED = np.hypot(GRID_X, GRID_Y) > 13


def exposed_ground(diff: np.ndarray, dx: float, dy: float) -> bool:
    x,y = dx*80/RADIUS,dy*80/RADIUS
    mask = EXPOSED & ((GRID_X-x)**2 + (GRID_Y-y)**2 <= 12**2)
    visible = diff[mask]
    # 两像素偏移就可能把一个未开图标完全压在箭头下，保留至少约四分之一的可见面积。
    return bool(visible.size>=114 and visible.mean()<13 and (visible>38).mean()<.055)


@dataclass
class PassEvidence:
    start: float
    last: float
    origin: Fix
    positions: set[tuple[int,int]]
    misses: int = 0
    entered: bool = False


@dataclass
class Evidence:
    start: float
    last: float
    frames: int = 1
    origin: Fix | None = None
    reviewed: bool = False
    last_xy: tuple[int, int] | None = None
    still_frames: int = 1


class Observer:
    def __init__(self, city: Image.Image, points: list[list[int]], report=None):
        self.report = report or (lambda *args: None)
        self.retry_until = 0.
        self.city = city if city.mode=='L' else city.convert('L')
        self._aligned_fix: Fix | None = None
        self._aligned: Image.Image | None = None
        self.points = points
        self.empty: dict[int, Evidence] = {}
        self.pass_clear: dict[int, PassEvidence] = {}
        self.pass_position: Fix | None = None
        self.clear_tiles: dict[int,float] = {}
        self.seen_boxes: set[int] = set()
        self.suspected_boxes: set[int] = set()
        self.settled: set[int] = set()
        self.visit: int | None = None
        self.away: dict[int,bool] = {}
        self.recovered: set[int] = set()
        self.group_origin: Fix | None = None
        self.group_clear: dict[int,Evidence] = {}
        self.group_blocked = False
        self.visible: dict[int, float] = {}
        self.active: tuple[int, Fix, float] | None = None
        self.opened_at: dict[int, float] = {}
        self.pending: tuple[int, float] | None = None
        self.reward_visible = False
        self.prompt_ratio = 1.
        self.tiers = {n:t for n,_,_,t,*_ in points}
        self.candidates: tuple[int,...] = ()

    def sees_prompt(self, image: Image.Image) -> bool:
        ratio = prompt_scale(image,self.prompt_ratio)
        if ratio is None:
            return False
        self.prompt_ratio = ratio
        return True

    def awaiting_reward(self) -> bool:
        if self.pending is None:
            return False
        now = time.monotonic()
        return now <= (self.retry_until or self.pending[1]+CHEST_WAIT)

    def read_reward(self, image: Image.Image, prompt_visible: bool) -> int | None:
        if not self.awaiting_reward():
            return None
        match = reward_match(image,self.prompt_ratio)
        if match is None and not HAS_TEMPLATES and image.size==(86,475):
            # 系统字形估算的缩放可能相差一格。交互提示还在时也检查，排除旧奖励。
            for ratio in (self.prompt_ratio+.025,self.prompt_ratio-.025):
                if .8 <= ratio <= 1.2 and (match:=reward_match(image,ratio)):
                    break
        visible = match is not None
        appeared = visible and not self.reward_visible
        self.reward_visible = visible
        now = time.monotonic()
        if prompt_visible or not visible:
            if self.retry_until:
                self.report('未记：数字未读齐时奖励图像中断',*self.candidates)
                self.pending = None
            elif prompt_visible and visible and appeared:
                self.report('等待：交互提示与奖励图像重叠',*self.candidates)
            return None
        if not appeared and not self.retry_until:
            return None
        tier = reward_tier(match)
        if tier is None:
            # 数字只有 8×12 像素，文字推算的比例偏一点就可能跨行。
            tiers = set()
            for delta in (-.0125,.0125,-.025,.025):
                ratio = self.prompt_ratio+delta
                if .8 <= ratio <= 1.2 and (trial:=reward_match(image,ratio)):
                    tiers.add(reward_tier(trial))
            tiers.discard(None)
            if len(tiers)!=1:
                # 动画初段数字可能还没显全，只重读同一条连续可见的奖励。
                if appeared:
                    self.retry_until = now+MERGE_WINDOW
                    self.report('等待：奖励档位不明确',*self.candidates)
                return None
            tier = tiers.pop()
        hits = [n for n in self.candidates if self.tiers[n]==tier]
        if len(hits)!=1:
            self.report('未记：同档邻箱重复' if hits else '未记：奖励图像档位与候选不符',*self.candidates)
            self.pending = None
            return None
        num = hits[0]
        self.pending = self.active = None
        return num

    def aligned_city(self, fix: Fix) -> Image.Image:
        # 只缓存干净底图。同一定位下所有点共用一次旋转，实景仍逐帧读取。
        if self._aligned is None or self._aligned_fix!=fix:
            tile = self.city.crop((fix.x-RADIUS,fix.y-RADIUS,fix.x+RADIUS,fix.y+RADIUS))
            self._aligned = tile.resize((160,160)).rotate(-fix.angle,Image.Resampling.BILINEAR)
            self._aligned_fix = fix
        return self._aligned

    def classify(self, im: Image.Image, fix: Fix, dx: float, dy: float, *, chest: bool=True) -> str:
        scale = 80 / RADIUS
        x, y = round(95.5 + dx * scale), round(95.5 + dy * scale)
        crop = im.crop((x-17, y-17, x+18, y+18))
        patch = np.asarray(crop.convert('L'), np.float32)
        if chest:
            score = icon_score(patch)
            if score > .73:
                return 'box'
            if score > .58:
                return 'maybe'
        dist = math.hypot(dx,dy)
        if not MIN_PASS_DIST <= dist <= PASS_APPROACH_DIST:
            return 'unknown'
        pos = (x-28, y-28, x-3, y-3)
        base = np.asarray(self.aligned_city(fix).crop(pos), np.float32)
        mask = None
        if dist < 13:
            # 10~13 单位贴近中央箭头，排除半径 13px 内的角色箭头像素后再比对路面。
            gy, gx = np.ogrid[y-8:y+9, x-8:x+9]
            mask = np.hypot(gx - 95.5, gy - 95.5) > 13
        if not clear_ground(patch, base, mask):
            return 'unknown'
        # 外圈只给途中延后积累证据，不放宽原有停步推测的范围。
        return 'clear' if dist<=17.5 else 'approach'

    def ground_error(self, im: Image.Image, fix: Fix) -> np.ndarray:
        # 先用箭头外侧的整块地图对齐，扣除小幅整体亮度偏移后再逐箱核对。
        base = np.asarray(self.aligned_city(fix).crop((45,45,115,115)),np.float32)
        patch = np.asarray(im.crop((64,64,128,128)).convert('L'),np.float32)
        delta = np.lib.stride_tricks.sliding_window_view(base,patch.shape)-patch
        bias = np.clip(np.median(delta[:,:,EXPOSED],axis=-1), -16, 16)
        errors = np.abs(delta - bias[:,:,None,None])
        scores = np.minimum(errors[:,:,EXPOSED],40).mean(axis=-1)
        return errors[np.unravel_index(scores.argmin(),scores.shape)]

    def check_group(self, im: Image.Image, fix: Fix, boxes: list[tuple], now: float,
                    result: list[int]) -> None:
        origin = self.group_origin
        if origin is None or math.hypot(origin.x-fix.x,origin.y-fix.y)>1.5:
            self.group_origin = fix
            self.group_clear.clear()
            self.group_since = now
        diff = self.ground_error(im,fix)
        for _,n,dx,dy,*_ in boxes:
            if n in result:
                continue
            if not exposed_ground(diff,dx,dy):
                if now-self.group_since>=1.2:
                    self.group_blocked = True
                    self.report('保留：邻箱位置被遮挡或地形不符',n)
                self.group_clear.pop(n,None)
                continue
            e = self.group_clear.get(n)
            if not e or now-e.last>.4:
                self.group_clear[n] = Evidence(now,now)
                continue
            e.last = now
            e.frames += 1
            if e.frames>=6 and now-e.start>=1.2:
                result.append(n)
                self.group_clear.pop(n)

    def pass_by(self, fix: Fix, clear: dict[int,float], now: float) -> set[int]:
        previous = self.pass_position
        self.pass_position = fix
        if previous and math.hypot(fix.x-previous.x,fix.y-previous.y)>12:
            self.pass_clear.clear()
            return set()
        # 允许单帧路面抖动或弱匹配跳过，但看到疑似图标、连续遮挡或超时立即清零。
        prior,self.pass_clear = self.pass_clear,{}
        empty = set()
        for n,e in prior.items():
            if n in clear or n in self.seen_boxes or n in self.suspected_boxes:
                continue
            if e.misses < 1 and 0<=now-e.last<=.75 and now-e.start<=3.2:
                e.misses += 1
                self.pass_clear[n] = e
        for n,dist in clear.items():
            e = prior.get(n)
            if not e or not 0<=now-e.last<=.75 or now-e.start>3.2:
                e = PassEvidence(now,now,fix,set())
            self.pass_clear[n] = e
            # 慢走时连续几帧可能落在同一整数坐标。续接时间，但不重复计位置。
            e.last = now
            e.misses = 0
            e.positions.add((fix.x,fix.y))
            # 普通箱仍须当前帧在内圈。固定图标点走出内圈后仍可用外圈的清晰帧补足步数。
            e.entered = dist<=MAX_PASS_DIST or (e.entered and n not in self.tiers)
            if (e.entered and len(e.positions)>=4 and now>=e.start+.44
                    and math.hypot(fix.x-e.origin.x,fix.y-e.origin.y)>=3):
                empty.add(n)
                del self.pass_clear[n]
        return empty

    def update(self, im: Image.Image, fix: Fix, ignored: set[int],
               hidden: list[int], prompt: Image.Image | None = None, *,
               local: list[tuple] | None = None) -> list[int]:
        now = time.monotonic()
        result = hidden.copy()
        self.seen_boxes.clear()
        self.suspected_boxes.clear()
        self.settled.clear()
        self.clear_tiles.clear()
        self.visit = None
        self.group_blocked = False
        if not HAS_VISION or fix.score < .50:
            self.empty.clear()
            self.group_clear.clear()
            self.group_origin = None
            self.active = None
            return result
        if local is None:
            local = nearby(fix,self.points,set(),False)
        boxes = [row for row in local if row[1] not in ignored]
        if self.away and fix.score>=.65:
            close = {n for d,n,*_ in local if d<=35}
            for n in self.away.keys()-close:
                self.away[n] = True
                self.empty.pop(n,None)
        clustered = len(local)>1 and local[1][0]<=10
        has_prompt = False
        if prompt is not None:
            has_prompt = self.watch_prompt(local,ignored,prompt,fix,now,result)
        else:
            self.active = None
        # 小地图只有平面位置。站在箱子上方、下方或隔墙时同样没有交互提示。
        for dist, num, dx, dy, *_ in boxes:
            if dist > 35:
                break
            state = self.classify(im, fix, dx, dy)
            if state == 'box':
                self.seen_boxes.add(num)
                self.away.pop(num,None)
                self.visible[num] = now
                if num in result and now-self.opened_at.get(num,-100)>4:
                    result.remove(num)
            elif state == 'maybe':
                self.suspected_boxes.add(num)
            if (state not in ('clear','approach') or fix.score<.65 or has_prompt or self.awaiting_reward()
                    or now - self.visible.get(num, -100) < 4):
                self.empty.pop(num, None)
                continue
            if num not in result:
                self.clear_tiles[num] = dist
            if state=='approach':
                self.empty.pop(num,None)
                continue
            if num in result:
                continue
            e = self.empty.get(num)
            xy = (fix.x, fix.y)
            if (not e or now-e.last>.4 or math.hypot(fix.x-e.origin.x,fix.y-e.origin.y)>2):
                self.empty[num] = Evidence(now, now, origin=fix, last_xy=xy)
                continue
            e.frames += 1
            e.last = now
            if xy == e.last_xy:
                e.still_frames += 1
            else:
                e.last_xy = xy
                e.still_frames = 1
            # 两次短停只对附近没有其他箱子的点生效，每次都要重新核对实景。
            if (not e.reviewed and e.frames>=5 and now-e.start>=.6 and num not in self.recovered
                    and (len(local)==1 or local[1][0]>35) and self.away.get(num) is not False):
                self.visit = num
                e.reviewed = True
            if e.frames >= 6 and now - e.start >= 1.2:
                if e.still_frames >= 4:
                    self.settled.add(num)
                result.append(num)
                self.empty.pop(num)
        group = [row for row in boxes if row[0]<=10]
        if (clustered and local[0][0]<=6 and fix.score>=.65 and prompt is not None
                and not has_prompt and not self.awaiting_reward()
                and all(now-self.visible.get(row[1],-100)>4 for row in group)):
            self.check_group(im,fix,group,now,result)
        else:
            self.group_clear.clear()
            self.group_origin = None
        return result

    def watch_prompt(self, local, ignored, prompt, fix, now, result) -> bool:
        close = [row for row in local if row[0] <= PROMPT_RADIUS]
        ids = tuple(row[1] for row in close)
        # 已收邻箱仍须参与排除，不能把它的奖励分配给唯一未收的箱子。
        has_prompt = bool(close and prompt is not None and self.sees_prompt(prompt))
        if has_prompt:
            self.seen_boxes.update(ids)
            self.pass_clear.clear()
            for n in ids:
                self.away.pop(n,None)
        if has_prompt and fix.score>=.60 and any(n not in ignored for n in ids):
            if len(close)>1:
                self.active = None
                self.arm(ids[0],now,ids)
            else:
                num = ids[0]
                self.arm(num,now)
                self.visible[num] = now
                if num in result:
                    result.remove(num)
                self.active = (num,fix,now)
        else:
            # 仅仅走开也会让提示消失，不能据此隐藏宝箱。
            self.active = None
        return has_prompt

    def arm(self, num: int, now: float, ids: tuple[int,...] = ()):
        ids = ids or (num,)
        if self.awaiting_reward() and set(ids).intersection(self.candidates):
            ids = tuple(sorted(set(self.candidates).union(ids)))
        else:
            self.reward_visible = False
            self.retry_until = 0.
        self.pending = (num,now)
        self.candidates = ids
        self.report('交互：图像识别到开箱提示',*ids)
