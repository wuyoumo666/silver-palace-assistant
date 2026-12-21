"""白银之城 · 柔雾钛金（Soft Smoked Charcoal & Muted Champagne）视觉主题与渲染原语。"""
from collections import OrderedDict
from functools import lru_cache
import math
from PIL import Image, ImageDraw, ImageTk

# 低对比柔雾高定色盘（柔和护眼、去硬框、去刺眼饱和度）
BG = '#16171b'
SIDE = '#191a1f'
PANEL = '#1f2026'
PANEL_HI = '#25262e'
TILE = '#262830'
TILE_HI = '#2e303a'
SLOT = '#141519'
ACTIVE = '#2c2924'
ACTIVE_EDGE = '#5c5242'
GOLD_BG = '#29251f'
GOLD_EDGE = '#5c503e'
WARN_BG = '#302325'
WARN_FG = '#dfb0aa'
WARN_EDGE = '#5d3e42'
BORDER = '#2b2d36'
BORDER_HI = '#393b46'
EDGE = '#262830'

TEXT = '#e5e3de'
DIM = '#999792'
MUTED = '#6d6c68'
# 柔雾铂银与低饱和沙金（柔和耐看）
MINT = '#cfc9be'
MINT_HI = '#e8e2d5'
GOLD = '#d9c298'
GOLD_HI = '#efe3cc'
GOLD_DEEP = '#b89f74'
INK = '#1e1b16'
PURPLE = '#b2a6cf'


def _rgba(color: str | tuple | None, alpha: int = 255) -> tuple[int, int, int, int] | None:
    if color is None:
        return None
    if isinstance(color, tuple):
        return color if len(color) == 4 else (*color, alpha)
    h = color.lstrip('#')
    if len(h) == 6:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha
    if len(h) == 8:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16)
    raise ValueError(color)


def _blend(a: tuple[int, int, int, int], b: tuple[int, int, int, int], t: float) -> tuple[int, int, int, int]:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _over(base: tuple[int, int, int, int], top: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    a = top[3] / 255.0
    r = round(base[0] * (1 - a) + top[0] * a)
    g = round(base[1] * (1 - a) + top[1] * a)
    b = round(base[2] * (1 - a) + top[2] * a)
    out_a = min(255, round(base[3] + (255 - base[3]) * a))
    return r, g, b, out_a


def _draw_grad_border(
    im: Image.Image,
    sr: int,
    top_col: tuple[int, int, int, int],
    bot_col: tuple[int, int, int, int],
    width: int,
    inset: int = 0,
):
    """极柔和的顶微光、底隐没发丝描边。"""
    sw, sh = im.size
    ring_mask = Image.new('L', (sw, sh), 0)
    rd = ImageDraw.Draw(ring_mask)
    rd.rounded_rectangle((inset, inset, sw - 1 - inset, sh - 1 - inset), max(0, sr - inset), outline=255, width=width)
    grad = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    step = max(2, sh // 18)
    for y in range(0, sh, step):
        c = _blend(top_col, bot_col, (y / max(1, sh - 1)) ** 0.8)
        gd.rectangle((0, y, sw, min(sh, y + step)), fill=c)
    border_img = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    border_img.paste(grad, (0, 0), ring_mask)
    im.alpha_composite(border_img)


def _add_ambient_glow(im: Image.Image, sr: int, glow_rgb: tuple[int, int, int], strength: int):
    """极轻柔、几乎察觉不到的漫射柔光，营造细腻丝绒空间感。"""
    sw, sh = im.size
    glow = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cx = sw // 2
    rx = round(sw * 0.48)
    ry = max(14, round(min(sh * 0.5, sw * 0.28)))
    rings = 10
    for i in range(rings, 0, -1):
        t = i / rings
        a = round(strength * ((1.0 - t) ** 1.7) / 3.8)
        if a <= 0:
            continue
        x0, y0 = cx - round(rx * t), -round(ry * 0.35 * t)
        x1, y1 = cx + round(rx * t), round(ry * t)
        gd.ellipse((x0, y0, x1, y1), fill=(*glow_rgb, a))
    clip = Image.new('L', (sw, sh), 0)
    ImageDraw.Draw(clip).rounded_rectangle((0, 0, sw - 1, sh - 1), sr, fill=255)
    clipped = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    clipped.paste(glow, (0, 0), clip)
    im.alpha_composite(clipped)


def make_surface(
    w: int,
    h: int,
    radius: int,
    fill: str | tuple | None,
    outline: str | tuple | None = None,
    fill_bottom: str | tuple | None = None,
    glint: str | tuple | None = None,
    stroke: int = 1,
    oversample: int = 2,
    outline_bottom: str | tuple | None = None,
    glow: tuple[int, int, int, int] | None = None,
    depth_lip: int = 0,
) -> Image.Image:
    """柔雾丝绒抗锯齿圆角表面（无生硬边框、无塑料厚底）。"""
    w, h = max(2, w), max(2, h)
    s = 2 if oversample >= 2 else 1
    sw, sh = w * s, h * s
    sr = max(0, min(radius * s, min(sw, sh) // 2))
    im = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    lip = depth_lip * s
    body_h = max(4, sh - lip)
    body_r = min(sr, body_h // 2)
    if lip > 0:
        d.rounded_rectangle((0, lip, sw - 1, sh - 1), body_r, fill=(10, 11, 14, 90))

    top_c = _rgba(fill)
    bot_c = _rgba(fill_bottom) if fill_bottom else top_c
    if top_c:
        if bot_c == top_c:
            d.rounded_rectangle((0, 0, sw - 1, body_h - 1), body_r, fill=top_c)
        else:
            grad = Image.new('RGBA', (sw, body_h), (0, 0, 0, 0))
            gd = ImageDraw.Draw(grad)
            step = max(2, body_h // 20)
            for y in range(0, body_h, step):
                c = _blend(top_c, bot_c, y / max(1, body_h - 1))
                gd.rectangle((0, y, sw, min(body_h, y + step)), fill=c)
            mask = Image.new('L', (sw, body_h), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw - 1, body_h - 1), body_r, fill=255)
            im.paste(grad, (0, 0), mask)

    if glow and top_c:
        _add_ambient_glow(im, body_r, glow[:3], glow[3])

    if glint and top_c and sw > body_r * 2 + 8:
        gc = _over(top_c, _rgba(glint))
        ins = max(1, stroke * s)
        d.line((body_r + 2, ins, sw - body_r - 3, ins), fill=gc, width=max(1, s))

    if outline:
        oc = _rgba(outline)
        sw_px = max(1, stroke * s)
        if outline_bottom:
            ob = _rgba(outline_bottom)
            target = im if lip == 0 else im.crop((0, 0, sw, body_h))
            _draw_grad_border(target, body_r, oc, ob, sw_px)
            if lip > 0:
                im.paste(target, (0, 0))
        elif oc[3] < 255 and top_c:
            ring = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
            ImageDraw.Draw(ring).rounded_rectangle((0, 0, sw - 1, body_h - 1), body_r, outline=oc, width=sw_px)
            im.alpha_composite(ring)
        else:
            d.rounded_rectangle((0, 0, sw - 1, body_h - 1), body_r, outline=oc, width=sw_px)

    return im.resize((w, h), Image.Resampling.LANCZOS) if s > 1 else im


@lru_cache(maxsize=160)
def render_surface(
    w: int,
    h: int,
    radius: int,
    fill: str | tuple | None,
    outline: str | tuple | None = None,
    fill_bottom: str | tuple | None = None,
    glint: str | tuple | None = None,
    stroke: int = 1,
    outline_bottom: str | tuple | None = None,
    glow: tuple[int, int, int, int] | None = None,
    depth_lip: int = 0,
) -> Image.Image:
    """2x 超采样抗锯齿柔雾底图（LRU 缓存）。"""
    return make_surface(
        w, h, radius, fill, outline, fill_bottom, glint, stroke,
        oversample=2, outline_bottom=outline_bottom, glow=glow, depth_lip=depth_lip,
    )


@lru_cache(maxsize=24)
def render_header_bar(w: int, h: int) -> Image.Image:
    """与画布自然融合的轻柔烟熏顶栏，无生硬截断感。"""
    w, h = max(4, w), max(4, h)
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    top_c = _rgba('#1d1e24')
    bot_c = _rgba('#18191e')
    for y in range(h):
        c = _blend(top_c, bot_c, y / max(1, h - 1))
        d.line((0, y, w, y), fill=c)
    _add_ambient_glow(im, 0, (224, 206, 174), 22)
    d.line((0, h - 1, w, h - 1), fill=_rgba('#252730'))
    return im


@lru_cache(maxsize=32)
def render_divider(w: int, h: int = 9, diamond: bool = True) -> Image.Image:
    """极淡雅的两端渐隐发丝分割线，中心点缀轻盈小菱点。"""
    s = 2
    sw, sh = max(20, w) * s, max(5, h) * s
    im = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cy = sh // 2
    cx = sw // 2
    gap = 10 * s if diamond else 0
    for x in range(0, sw, 2):
        dist_center = abs(x - cx)
        if dist_center < gap:
            continue
        edge_t = 1.0 - min(1.0, abs(x - cx) / max(1, sw / 2))
        a = round(58 * (edge_t ** 0.85))
        if a > 2:
            col = (217, 194, 152, a) if (diamond and dist_center < 44 * s) else (175, 174, 178, round(a * 0.72))
            d.rectangle((x, cy - 1, x + 1, cy), fill=col)
    if diamond:
        r = 2.6 * s
        pts = [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
        d.polygon(pts, fill=_rgba(GOLD, 165))
    return im.resize((max(20, w), max(5, h)), Image.Resampling.LANCZOS)


@lru_cache(maxsize=64)
def render_glyph(kind: str, size: int, color: str = GOLD) -> Image.Image:
    """4x 超采样极简纤细单线矢量微图标。"""
    s = 4
    n = max(12, size) * s
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    p = lambda v: round(v * n / 24)
    c = _rgba(color)
    dim_c = (*c[:3], 130)
    w = max(2, p(1.5))

    if kind == 'map':
        pts = [(p(3.5), p(6.5)), (p(9), p(4.6)), (p(15), p(6.8)), (p(20.5), p(4.9)),
               (p(20.5), p(17.4)), (p(15), p(19.3)), (p(9), p(17.1)), (p(3.5), p(19.0))]
        d.polygon(pts, fill=(*c[:3], 16))
        d.line(pts + [pts[0]], fill=c, width=w, joint='curve')
        d.line((p(9), p(5.0), p(9), p(16.8)), fill=dim_c, width=max(1, p(1.2)))
        d.line((p(15), p(7.0), p(15), p(19.0)), fill=dim_c, width=max(1, p(1.2)))
        d.ellipse((p(10.8), p(9.7), p(13.2), p(12.1)), fill=c)
    elif kind == 'book':
        d.rounded_rectangle((p(4.6), p(3.8), p(19.4), p(20.2)), p(2.8), fill=(*c[:3], 14), outline=c, width=w)
        d.line((p(8.2), p(4.2), p(8.2), p(19.8)), fill=dim_c, width=max(1, p(1.2)))
        d.line((p(10.8), p(8.8), p(16.4), p(8.8)), fill=c, width=max(1, p(1.4)))
        d.line((p(10.8), p(12.4), p(15.4), p(12.4)), fill=dim_c, width=max(1, p(1.3)))
        d.line((p(10.8), p(16.0), p(14.4), p(16.0)), fill=dim_c, width=max(1, p(1.3)))
    elif kind == 'pad':
        d.rounded_rectangle((p(3.2), p(6.4), p(20.8), p(17.6)), p(5.4), fill=(*c[:3], 14), outline=c, width=w)
        d.line((p(7.0), p(12), p(11.0), p(12)), fill=c, width=max(2, p(1.5)))
        d.line((p(9.0), p(10), p(9.0), p(14)), fill=c, width=max(2, p(1.5)))
        d.ellipse((p(14.2), p(9.7), p(16.2), p(11.7)), fill=c)
        d.ellipse((p(16.4), p(12.1), p(18.4), p(14.1)), fill=dim_c)
    elif kind == 'gear':
        for y, dot_x in ((7.4, 9.4), (12.0, 15.0), (16.6, 10.8)):
            d.line((p(4.2), p(y), p(19.8), p(y)), fill=dim_c, width=max(1, p(1.4)))
            d.ellipse((p(dot_x - 2.0), p(y - 2.0), p(dot_x + 2.0), p(y + 2.0)), fill=_rgba(TILE), outline=c, width=max(2, p(1.5)))
    elif kind == 'camera':
        for (x0, y0, x1, y1, x2, y2) in (
            (4.4, 8.6, 4.4, 4.4, 8.6, 4.4),
            (15.4, 4.4, 19.6, 4.4, 19.6, 8.6),
            (4.4, 15.4, 4.4, 19.6, 8.6, 19.6),
            (15.4, 19.6, 19.6, 19.6, 19.6, 15.4),
        ):
            d.line((p(x0), p(y0), p(x1), p(y1), p(x2), p(y2)), fill=c, width=w, joint='curve')
        d.ellipse((p(9.4), p(9.4), p(14.6), p(14.6)), outline=dim_c, width=max(1, p(1.4)))
    elif kind == 'warn':
        pts = [(p(12), p(4.4)), (p(20.0), p(18.6)), (p(4.0), p(18.6))]
        d.polygon(pts, fill=(*c[:3], 20))
        d.line(pts + [pts[0]], fill=c, width=w, joint='curve')
        d.line((p(12), p(9.4), p(12), p(13.8)), fill=c, width=max(2, p(1.6)))
        d.ellipse((p(11.1), p(15.4), p(12.9), p(17.2)), fill=c)

    return im.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=64)
def render_emblem(size: int, active: bool = False, phase: int = 0) -> Image.Image:
    """4x 超采样柔雾极简罗盘徽标（低饱和香槟沙金 + 雾灰表盘）。"""
    s = 4
    n = max(16, size) * s
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    p = lambda v: round(v * n / 40)

    bg_top = (52, 46, 37, 255) if active else (40, 42, 50, 255)
    bg_bot = (36, 32, 26, 255) if active else (30, 31, 38, 255)
    grad = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(0, n, 4):
        gd.rectangle((0, y, n, min(n, y + 4)), fill=_blend(bg_top, bg_bot, y / max(1, n - 1)))
    mask = Image.new('L', (n, n), 0)
    ImageDraw.Draw(mask).rounded_rectangle((p(1), p(1), p(39), p(39)), p(12), fill=255)
    im.paste(grad, (0, 0), mask)

    border_top = (156, 138, 106, 200) if active else (96, 98, 110, 165)
    border_bot = (84, 74, 58, 140) if active else (54, 56, 66, 130)
    _draw_grad_border(im, p(12), border_top, border_bot, max(2, p(1.1)), inset=p(1))

    cx, cy = n / 2, n / 2
    ang = -45 + (phase % 360)
    ring_c = (217, 194, 152, 195) if active else (182, 180, 178, 140)
    fx = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    sweep_col = (217, 194, 152, 56) if active else (217, 194, 152, 34)
    fd.pieslice((cx - p(12.0), cy - p(12.0), cx + p(12.0), cy + p(12.0)), ang - 52, ang, fill=sweep_col)
    for r, col, w in ((12.2, ring_c, 1.2), (7.2, (*ring_c[:3], 90), 0.9)):
        fd.ellipse((cx - p(r), cy - p(r), cx + p(r), cy + p(r)), outline=col, width=max(2, p(w)))
    for deg in (0, 90, 180, 270):
        rad = math.radians(deg)
        fd.line((cx + p(10.6) * math.cos(rad), cy + p(10.6) * math.sin(rad),
                 cx + p(13.6) * math.cos(rad), cy + p(13.6) * math.sin(rad)),
                fill=(*ring_c[:3], 185), width=max(2, p(1.0)))
    im.alpha_composite(fx)

    rad = math.radians(ang)
    tip = (cx + p(11.4) * math.cos(rad), cy + p(11.4) * math.sin(rad))
    tail = (cx - p(5.4) * math.cos(rad), cy - p(5.4) * math.sin(rad))
    perp = rad + math.pi / 2
    left = (cx + p(2.6) * math.cos(perp), cy + p(2.6) * math.sin(perp))
    right = (cx - p(2.6) * math.cos(perp), cy - p(2.6) * math.sin(perp))
    d.polygon([tip, left, tail], fill=_rgba(GOLD_HI))
    d.polygon([tip, right, tail], fill=_rgba(GOLD_DEEP))
    d.ellipse((cx - p(2.4), cy - p(2.4), cx + p(2.4), cy + p(2.4)), fill=_rgba(TEXT), outline=_rgba(BG), width=max(1, p(0.8)))

    return im.resize((size, size), Image.Resampling.LANCZOS)


def round_image(
    im: Image.Image,
    radius: int,
    border: str | tuple | None = (255, 250, 240, 28),
    scrim_top: int = 0,
    scrim_bottom: int = 0,
    corners: bool = False,
) -> Image.Image:
    """纯净柔和的抗锯齿圆角相框（去硬框角标，保留轻柔暗幕与丝绒细边）。"""
    src = im.convert('RGBA')
    w, h = src.size
    if scrim_top > 0:
        band_h = min(h, scrim_top)
        scrim = Image.new('RGBA', (w, band_h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(scrim)
        for y in range(band_h):
            t = 1.0 - y / max(1, band_h - 1)
            a = round(185 * (t ** 1.4))
            sd.line((0, y, w, y), fill=(20, 21, 25, a))
        src.alpha_composite(scrim, (0, 0))
    if scrim_bottom > 0:
        band_h = min(h, scrim_bottom)
        scrim = Image.new('RGBA', (w, band_h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(scrim)
        for y in range(band_h):
            t = y / max(1, band_h - 1)
            a = round(190 * (t ** 1.45))
            sd.line((0, y, w, y), fill=(20, 21, 25, a))
        src.alpha_composite(scrim, (0, h - band_h))

    s = 2
    mask = Image.new('L', (w * s, h * s), 0)
    r = max(0, min(radius * s, min(w, h) * s // 2))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * s - 1, h * s - 1), r, fill=255)
    mask = mask.resize((w, h), Image.Resampling.LANCZOS)
    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    out.paste(src, (0, 0), mask)

    if border:
        frame = Image.new('RGBA', (w * s, h * s), (0, 0, 0, 0))
        bc = _rgba(border)
        bot_bc = (bc[0], bc[1], bc[2], max(12, bc[3] // 2))
        _draw_grad_border(frame, r, bc, bot_bc, s)
        out.alpha_composite(frame.resize((w, h), Image.Resampling.LANCZOS))
    return out


class TkAssetCache:
    """绑定到单个 Radar 实例的 PhotoImage LRU 缓存，避免跨 Tk root 失效与 GDI 增长。"""

    def __init__(self, limit: int = 200):
        self.limit = limit
        self._cache: OrderedDict[tuple, ImageTk.PhotoImage] = OrderedDict()
        self._frame_refs: list[ImageTk.PhotoImage] = []

    def begin_frame(self):
        self._frame_refs.clear()

    def hold(self, photo: ImageTk.PhotoImage) -> ImageTk.PhotoImage:
        self._frame_refs.append(photo)
        return photo

    def _get(self, key: tuple, factory) -> ImageTk.PhotoImage:
        photo = self._cache.get(key)
        if photo is not None:
            self._cache.move_to_end(key)
            return photo
        photo = ImageTk.PhotoImage(factory())
        self._cache[key] = photo
        if len(self._cache) > self.limit:
            self._cache.popitem(last=False)
        return photo

    def surface(
        self,
        w: int,
        h: int,
        radius: int,
        fill: str | tuple | None,
        outline: str | tuple | None = None,
        fill_bottom: str | tuple | None = None,
        glint: str | tuple | None = None,
        stroke: int = 1,
        outline_bottom: str | tuple | None = None,
        glow: tuple[int, int, int, int] | None = None,
        depth_lip: int = 0,
    ) -> ImageTk.PhotoImage:
        key = ('surf', w, h, radius, fill, outline, fill_bottom, glint, stroke, outline_bottom, glow, depth_lip)
        return self._get(key, lambda: render_surface(
            w, h, radius, fill, outline, fill_bottom, glint, stroke, outline_bottom, glow, depth_lip
        ))

    def emblem(self, size: int, active: bool = False, phase: int = 0) -> ImageTk.PhotoImage:
        key = ('emblem', size, active, phase)
        return self._get(key, lambda: render_emblem(size, active, phase))

    def header_bar(self, w: int, h: int) -> ImageTk.PhotoImage:
        key = ('hbar', w, h)
        return self._get(key, lambda: render_header_bar(w, h))

    def divider(self, w: int, h: int = 9, diamond: bool = True) -> ImageTk.PhotoImage:
        key = ('div', w, h, diamond)
        return self._get(key, lambda: render_divider(w, h, diamond))

    def glyph(self, kind: str, size: int, color: str = GOLD) -> ImageTk.PhotoImage:
        key = ('glyph', kind, size, color)
        return self._get(key, lambda: render_glyph(kind, size, color))
