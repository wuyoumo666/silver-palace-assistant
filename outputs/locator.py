from dataclasses import dataclass
from pathlib import Path
import math
import os
import sys
import time
import numpy as np
from PIL import Image, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent
# 免安装版更换程序目录后仍沿用同一份地图和进度。
FROZEN = getattr(sys, 'frozen', False)
DATA_DIR = Path(os.environ['LOCALAPPDATA']) / 'SilverPalaceAssistant' if FROZEN else ROOT
LIBRARY = DATA_DIR / 'library-map'
USE_LOCAL = not FROZEN and (ROOT/'chests.json').is_file() and not {'--import-library','--library'}.intersection(sys.argv)
BASE = ROOT if USE_LOCAL else LIBRARY
RADIUS = 54
DEG = np.deg2rad(np.arange(360))[:, None]
RAD = np.arange(67, 94)
Y = np.rint(95.5 - np.cos(DEG) * RAD).astype(int)
X = np.rint(95.5 + np.sin(DEG) * RAD).astype(int)


@dataclass(frozen=True)
class Fix:
    x: int
    y: int
    angle: int
    score: float


def compass(frame: Image.Image) -> int | None:
    # 四枚罗盘字母全在同一圆周上。用暗底与两侧亮边的差值，先求出模 90 度的角度。
    ring = np.asarray(frame, np.float32)[Y, X]
    centers = ring[:, 10:17].mean(1)
    sides = (ring[:, 2:6].mean(1) + ring[:, 20:24].mean(1)) / 2
    diff = (centers - sides).reshape(4, 90)
    # 按原来的累加顺序取环形窗口，避免每帧复制 11 次整圈。
    ring_diff = np.concatenate((diff[:, -5:], diff, diff[:, :5]), axis=1)
    arcs = sum(ring_diff[:, i:i+90] for i in range(10, -1, -1)) / 11
    smooth = arcs.mean(0)
    angle = int(smooth.argmin())
    # 与同一圈背景比较，至少三枚字母同时有暗底，避免把低亮噪声放大成方向。
    depth = np.median(smooth) - smooth[angle]
    if depth < max(4., 1.5 * smooth.std()) or np.count_nonzero(arcs[:, angle] < -3) < 3:
        return None
    return angle


def detail(im: Image.Image, dtype: type = np.float32) -> np.ndarray:
    blur = im.filter(ImageFilter.GaussianBlur(4))
    diff = np.subtract(np.asarray(im), np.asarray(blur), dtype=dtype)
    return np.clip(diff, -45, 45, out=diff)


def overexposed(pixels: np.ndarray) -> bool:
    # 只有亮暗像素刚好各半时，才需要取中间两项的平均值。
    bright = 2 * np.count_nonzero(pixels >= 205)
    return bright > pixels.size or (bright == pixels.size and float(np.median(pixels)) >= 205)


def normalize_frame(frame: Image.Image) -> Image.Image:
    low, high = frame.getextrema()
    if high - low < 8:
        return frame
    pixels = np.asarray(frame)
    # HDR 过曝发白时像素挤在高亮区，个别暗点可能让 extrema 跨度过大而跳过普通拉伸。
    if overexposed(pixels):
        arr = pixels.astype(np.float32)
        p2, p98 = np.percentile(arr, (2, 98))
        if p98 - p2 >= 8:
            scaled = np.clip((arr - p2) / (p98 - p2), 0.0, 1.0)
            return Image.fromarray(np.rint((scaled ** 1.35) * 255).astype(np.uint8), 'L')
    if high - low < 144:
        return ImageOps.autocontrast(frame, cutoff=1)
    return frame


def spectrum(arr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return np.fft.rfft2(arr), np.fft.rfft2(arr * arr)


class Matcher:
    def __init__(self, size: int, shape: tuple[int, int]):
        self.size, self.shape = size, shape
        y, x = np.ogrid[:size, :size]
        radius = np.hypot(y - (size-1)/2, x - (size-1)/2) / size
        self.mask = ((radius < .435) & (radius > .10)).astype('f')
        self.area = self.mask.sum()
        self.weight = self.transform(self.mask)

    def transform(self, data: np.ndarray) -> np.ndarray:
        result = np.fft.rfft2(data, s=self.shape, axes=(0, 1))
        return np.conjugate(result, out=result)

    def norm(self, power: np.ndarray) -> np.ndarray:
        norm = np.fft.irfft2(power * self.weight)
        np.maximum(norm, self.area * 90, out=norm)
        return np.sqrt(norm, out=norm)

    def matches(self, frame: Image.Image, angle: int, base: np.ndarray,
                norm: np.ndarray) -> list[Fix]:
        patch = frame.rotate(angle, Image.Resampling.BILINEAR).crop((16, 16, 176, 176))
        data = detail(patch.resize((self.size, self.size)))
        data -= (data * self.mask).sum() / self.area
        data *= self.mask
        energy = np.sqrt((data * data).sum())
        if energy < 5 * np.sqrt(self.area):
            return []
        transformed = self.transform(data)
        np.multiply(base, transformed, out=transformed)
        h, w = self.shape[0]-self.size+1, self.shape[1]-self.size+1
        scores = np.fft.irfft2(transformed)[:h, :w] / (energy * norm[:h, :w])
        # 同一街角附近的像素算一个候选，另找一处独立的相似地形。
        hits = []
        r = self.size//11
        for _ in range(2):
            y, x = np.unravel_index(scores.argmax(), scores.shape)
            hits.append(Fix(int(x) + self.size//2, int(y) + self.size//2, angle, float(scores[y, x])))
            scores[max(0,y-r):y+r+1,max(0,x-r):x+r+1] = -np.inf
        return hits


class Locator:
    def __init__(self, city: Image.Image):
        gray = city if city.mode=='L' else city.convert('L')
        self.coarse = Matcher(27, (512, 768))
        self.fine = Matcher(108, (224, 224))
        self.base, power = spectrum(detail(gray.resize((768, 512))))
        self.norm = self.coarse.norm(power)
        # detail 是范围在 -45 至 45 之间的整数差。只在计算定位小块时转回浮点。
        self.city = np.pad(detail(gray, np.int16).astype(np.int8), 112)
        self.motion_predict = True
        self.reset()

    def reset(self) -> None:
        self._tile: tuple[int, int, np.ndarray, np.ndarray] | None = None
        self.last: Fix | None = None
        self.candidate: Fix | None = None
        self.last_time = 0.0
        self.stop_motion()

    def stop_motion(self) -> None:
        self.last_speed: tuple[float, float] = (0.0, 0.0)
        self.velocity: tuple[float, float] = (0.0, 0.0)

    def _record_fix(self, hit: Fix | None) -> None:
        now = time.monotonic()
        if hit and self.motion_predict and self.last and self.last_time:
            dt = now - self.last_time
            dx, dy = hit.x - self.last.x, hit.y - self.last.y
            if 0.03 <= dt <= 0.45 and 2 <= math.hypot(dx, dy) <= 24:
                vx, vy = dx / dt, dy / dt
                px, py = self.last_speed
                speed, prev = math.hypot(vx,vy), math.hypot(px,py)
                # 连续两步方向相近且速度没有骤变，才启用预测。
                if prev*.5 <= speed <= prev*2 and vx*px+vy*py >= .9*speed*prev:
                    ax, ay = self.velocity if self.velocity != (0.,0.) else self.last_speed
                    self.velocity = (ax * .55 + vx * .45, ay * .55 + vy * .45)
                else:
                    self.velocity = (0.,0.)
                self.last_speed = vx,vy
            else:
                self.stop_motion()
        else:
            self.stop_motion()
        if hit:
            self.last = hit
            self.last_time = now

    def predicted_center(self, now: float | None = None) -> tuple[int, int] | None:
        if not (self.motion_predict and self.last and self.last_time):
            return None
        dt = (time.monotonic() if now is None else now) - self.last_time
        if not (0.03 <= dt <= 0.45):
            return None
        dx, dy = self.velocity[0] * dt, self.velocity[1] * dt
        step = math.hypot(dx, dy)
        if step < 4.0:
            return None
        if step > 14.0:
            scale = 14.0 / step
            dx, dy = dx * scale, dy * scale
        h, w = self.city.shape
        px = max(0, min(w - 224, round(self.last.x + dx)))
        py = max(0, min(h - 224, round(self.last.y + dy)))
        if math.hypot(px-self.last.x,py-self.last.y) >= 4:
            return px, py
        return None

    def refine(self, frame: Image.Image, x: int, y: int, angle: int) -> Fix | None:
        h, w = self.city.shape
        x = max(0, min(w - 224, int(x)))
        y = max(0, min(h - 224, int(y)))
        # 只复用同一块静态底图。转身或画面变化时，仍逐帧重新匹配。
        if self._tile is None or self._tile[:2] != (x, y):
            base, power = spectrum(self.city[y:y+224, x:x+224].astype(np.float32))
            self._tile = x, y, base, self.fine.norm(power)
        _, _, base, norm = self._tile
        hits = self.fine.matches(frame, angle, base, norm)
        if not hits or hits[0].score < .37 or hits[0].score-hits[1].score < .08:
            return None
        result = hits[0]
        return Fix(x + result.x - 112, y + result.y - 112, angle, result.score)

    def locate(self, image: Image.Image) -> Fix | None:
        hit = self.search(image)
        if hit:
            self._record_fix(hit)
        return hit

    def track(self, image: Image.Image) -> Fix | None:
        hit = self.search(image)
        prev, self.candidate = self.candidate, None
        if hit and self.last and math.hypot(hit.x-self.last.x,hit.y-self.last.y)>24:
            if not prev or math.hypot(hit.x-prev.x,hit.y-prev.y)>10:
                self.candidate = hit
                self.stop_motion()
                return None
        self._record_fix(hit)
        return hit

    def search(self, image: Image.Image) -> Fix | None:
        frame = image.convert('L')
        angle = compass(frame)
        norm = normalize_frame(frame)
        if angle is None:
            if norm is frame:
                return None
            # 仅对过曝发白图重试一次罗盘，避免把低对比度纯噪声放大成假方向。
            low, high = frame.getextrema()
            if high - low < 16 or not overexposed(np.asarray(frame)):
                return None
            angle = compass(norm)
            if angle is None:
                return None
        frame = norm
        angles = [angle + i * 90 for i in range(4)]
        if self.last:
            prev = self.last
            angles.sort(key=lambda a: abs((a - prev.angle + 180) % 360 - 180))
            pred = self.predicted_center()
            if pred:
                hit = self.refine(frame, pred[0], pred[1], angles[0])
                if hit:
                    return hit
            hit = self.refine(frame, prev.x, prev.y, angles[0])
            if hit:
                return hit
        # 转身或传送后重新搜全城，模糊时宁可暂时不显示。
        hits = [h for a in angles for h in self.coarse.matches(frame,a,self.base,self.norm)]
        hits.sort(key=lambda h:-h.score)
        if not hits or hits[0].score < .48 or hits[0].score-hits[1].score < .06:
            return None
        h = hits[0]
        return self.refine(frame, h.x * 4 + 2, h.y * 4 + 2, h.angle)


def nearby(fix: Fix, points: list[list[int]], done: set[int], underground: bool) -> list[tuple]:
    a = math.radians(fix.angle)
    c, s = math.cos(a), math.sin(a)
    found = []
    for num, x, y, tier, area, layer in points:
        if num in done or bool(layer) != underground:
            continue
        dx, dy = x / 2 - fix.x, y / 2 - fix.y
        dist = math.hypot(dx, dy)
        if dist <= RADIUS * 3:
            found.append((dist, num, dx*c - dy*s, dx*s + dy*c, tier, area))
    return sorted(found)
