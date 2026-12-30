"""游戏内 Apple 液态黑曜石灵动岛内容绘制。只在目标或画面变化时绘制，开合时复用图层。"""
from functools import lru_cache
import math
import re
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps
from atlas_data import INFO, FLOORS, ENTRIES, offset, relative, picture_path
from atlas_panel import GUIDES
from gamepad import describe, key_name
from navigation import distance
from ui_font import FALLBACK
from roads import length_of
from quests import QUESTS, zones
from theme import round_image, render_divider, render_surface

# 游戏内灵动岛：Apple 液态黑曜石胶囊 + 温润鎏金/翡翠绿呼吸光晕
BG = '#10131a'
TEXT = '#f5f6f8'
DIM = '#a4a8b4'
MUTED = '#737887'
EMERALD = '#30d158'
EMERALD_HI = '#7de99b'
AMBER = '#dbb976'
AMBER_HI = '#f6dfa8'
INK = '#121316'
EDGE = (219, 185, 118, 42)
WIDTH = 352
HEAD_H = 44
INSET = 14
CARD_W = WIDTH - 2 * INSET
RADIUS = 14
DISTANCE = re.compile(r'(沿街|直线)?\s*(约?)\s*(\d+)\s*米')


@lru_cache(maxsize=24)
def font(px: int, bold: bool):
    try:
        return ImageFont.truetype('msyhbd.ttc' if bold else 'msyh.ttc', max(8, px))
    except OSError:
        return ImageFont.truetype(str(FALLBACK) if FALLBACK.exists() else 'arial.ttf', max(8, px))


@lru_cache(maxsize=8)
def photo(key: str, width: int, height: int):
    """加载实景参考图；遇到竖屏截图时用暗色柔焦背景铺满横框，避免缩成细竖条。"""
    path = picture_path(key)
    if not path.exists():
        return None
    with Image.open(path) as raw:
        rgb = raw.convert('RGB')
        if rgb.height > rgb.width * 1.05 and width > height:
            bg = ImageOps.fit(rgb, (width, height), Image.Resampling.BILINEAR)
            bg = bg.filter(ImageFilter.GaussianBlur(radius=max(6, round(height * 0.08))))
            dark = Image.new('RGBA', (width, height), (12, 15, 22, 142))
            canvas = Image.alpha_composite(bg.convert('RGBA'), dark).convert('RGB')
            fg = ImageOps.contain(rgb, (width, height), Image.Resampling.LANCZOS)
            canvas.paste(fg, ((width - fg.width) // 2, (height - fg.height) // 2))
            return canvas
        return ImageOps.contain(rgb, (width, height), Image.Resampling.LANCZOS)


@lru_cache(maxsize=12)
def aura_glow(height: int, mood: str) -> Image.Image:
    """光晕只围绕徽章，边缘透明，居中展开时也不会露出竖向切线。"""
    h = max(20, height)
    size = round(h * 1.42), round(h * 1.25)
    palette = {
        'ok': (48, 209, 108, 44),
        'near': (78, 228, 150, 36),
        'code': (240, 202, 126, 34),
        'area': (255, 195, 105, 42),
        'search': (146, 186, 255, 26),
        'normal': (219, 185, 118, 23),
    }
    color = palette.get(mood, palette['normal'])
    im = Image.new('RGBA', size, color)
    mask = Image.radial_gradient('L').point(lambda v: round(color[3] * max(0, 1 - (v / 180) ** 2) ** 3))
    im.putalpha(mask.resize(size, Image.Resampling.BILINEAR))
    return im


@lru_cache(maxsize=64)
def icon(size: int, angle: int, kind: str):
    """4x 超采样极简矢量徽章图标（Apple 液态灵动岛风格）。"""
    s = 4
    n = max(16, size) * s
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    p = lambda x: round(x * n / 44)

    if kind == 'area':
        d.ellipse((p(5), p(5), p(39), p(39)), fill=(249, 197, 128, 14))
        d.ellipse((p(8), p(8), p(36), p(36)), fill=(242, 199, 124, 21),
                  outline=(246, 214, 154, 124), width=p(1))
        star = [(22, 10), (25, 19), (32, 22), (25, 25), (22, 34), (19, 25), (12, 22), (19, 19)]
        d.polygon([(p(x), p(y)) for x, y in star], fill=AMBER_HI)
        d.polygon([(p(x), p(y)) for x, y in ((12, 22), (22, 22), (22, 34), (19, 25))], fill=AMBER)
        d.ellipse((p(19.5), p(19.5), p(24.5), p(24.5)), fill='#244937')
        d.ellipse((p(20.5), p(20.5), p(23.5), p(23.5)), fill=EMERALD_HI)
    elif kind == 'ok':
        # 翡翠绿呼吸双环 + 精致勾选徽章
        d.ellipse((p(4.0), p(4.0), p(40.0), p(40.0)), fill=(48, 209, 88, 26))
        d.ellipse((p(7.2), p(7.2), p(36.8), p(36.8)), fill=(48, 209, 88, 54),
                  outline=(125, 233, 155, 110), width=max(1, p(1.0)))
        d.ellipse((p(10.5), p(10.5), p(33.5), p(33.5)), fill=EMERALD)
        d.line([p(i) for i in (16.0, 22.3, 20.1, 26.5, 28.6, 17.6)], INK, max(2, p(2.7)), joint='curve')
    elif kind == 'search':
        d.ellipse((p(7.0), p(7.0), p(37.0), p(37.0)), fill=(146, 186, 255, 22),
                  outline=(180, 206, 255, 76), width=max(1, p(1.1)))
        d.ellipse((p(13.2), p(13.2), p(30.8), p(30.8)), outline=TEXT, width=max(2, p(1.7)))
        d.ellipse((p(19.3), p(19.3), p(24.7), p(24.7)), fill=AMBER_HI)
    elif kind == 'near':
        # 贴近目标：温润翡翠声呐脉冲环 + 柔白内核
        d.ellipse((p(4.2), p(4.2), p(39.8), p(39.8)), fill=(48, 209, 88, 24))
        d.ellipse((p(9.0), p(9.0), p(35.0), p(35.0)), fill=(48, 209, 88, 36),
                  outline=EMERALD, width=max(2, p(1.9)))
        d.ellipse((p(16.4), p(16.4), p(27.6), p(27.6)), fill=EMERALD_HI)
        d.ellipse((p(19.6), p(19.6), p(24.4), p(24.4)), fill='#ffffff')
    else:
        # 温润磨砂圆徽章 + 鎏金双面指针
        d.ellipse((p(7.5), p(7.5), p(36.5), p(36.5)), fill=(255, 255, 255, 20),
                  outline=(219, 185, 118, 84), width=max(1, p(1.1)))
        c, sn = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        shape = ((0, -11.4), (-8.4, 8.6), (0, 4.6), (8.4, 8.6))
        pts = [(p(22 + x * c - y * sn), p(22 + x * sn + y * c)) for x, y in shape]
        d.line(pts + [pts[0]], (10, 12, 16, 215), max(2, p(2.4)), joint='curve')
        d.polygon(pts, fill=AMBER)
        d.polygon([pts[0], pts[2], pts[3]], fill=AMBER_HI)
        d.line([pts[0], pts[2]], '#b58d46', max(1, p(0.85)))
    return im.resize((size, size), Image.Resampling.LANCZOS)


def compact_elevation(diff: str) -> str:
    """把「高约6米 / 低约4米」浓缩为紧凑角标「↑6m / ↓4m」，避免挤掉左侧地名。"""
    if not diff or diff == '大致同高':
        return ''
    if diff.startswith('高'):
        return '↑' + diff[1:].replace('约', '').replace('米', 'm')
    if diff.startswith('低'):
        return '↓' + diff[1:].replace('约', '').replace('米', 'm')
    return diff


@lru_cache(maxsize=64)
def hold_ring(size: int, step: int, emerald: bool = False) -> Image.Image:
    """4x 超采样顺时针长按进度环（step 为 0~50 的量化刻度，零锯齿高复用）。"""
    s = 4
    n = max(16, size) * s
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    if step <= 0:
        return im.resize((size, size), Image.Resampling.LANCZOS)
    d = ImageDraw.Draw(im)
    p = lambda x: round(x * n / 44)
    frac = min(1.0, step / 50.0)
    box = (p(5.2), p(5.2), p(38.8), p(38.8))
    w = max(2, p(2.4))
    d.ellipse(box, outline=(255, 255, 255, 36), width=w)
    col = EMERALD_HI if emerald else AMBER_HI
    end_deg = -90.0 + 360.0 * frac
    d.arc(box, -90.0, end_deg, fill=col, width=w)
    rad = math.radians(end_deg)
    cx, cy, r = p(22.0), p(22.0), p(16.8)
    tx, ty = cx + r * math.cos(rad), cy + r * math.sin(rad)
    dot_r = max(2, p(1.6))
    d.ellipse((tx - dot_r, ty - dot_r, tx + dot_r, ty + dot_r), fill='#ffffff')
    return im.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=16)
def activity_ring(size: int, percent: int, emerald: bool) -> Image.Image:
    """只按整数百分比缓存 4 倍采样的圆环，开合时整张卡片跟随弹簧显露。"""
    n = size * 4
    im = Image.new('RGBA', (n, n))
    d = ImageDraw.Draw(im)
    c, radius, half = (n - 1) / 2, n * .425, n * .043
    start, end = (EMERALD, EMERALD_HI) if emerald else (AMBER, AMBER_HI)
    low, high = ImageColor.getrgb(start), ImageColor.getrgb(end)
    pad = c - radius - half
    d.ellipse((pad, pad, n - 1 - pad, n - 1 - pad), outline=(*low, 46), width=round(2 * half))
    if percent > 0:
        # 相邻圆头沿弧线重叠，颜色沿弧长渐变，满环保留亮色终点。
        angle = math.tau * percent / 100
        steps = max(1, math.ceil(radius * angle / (half * .36)))
        for i in range(steps + 1):
            t = i / steps
            x, y = c + radius * math.sin(t * angle), c - radius * math.cos(t * angle)
            color = tuple(round(a + (b - a) * t) for a, b in zip(low, high))
            d.ellipse((x - half, y - half, x + half, y + half), fill=color)
        dot = half * .52
        d.ellipse((x - dot, y - dot, x + dot, y + dot), fill='#eefff3' if emerald else '#fff8e3')
    return im.resize((size, size), Image.Resampling.LANCZOS)


def header_mood(text: str, dx: float, dy: float) -> str:
    if not text:
        return 'normal'
    if text.startswith('您已进入 '):
        return 'area'
    if text.startswith(('已记录', '已自动记录', '已撤销', '顺路跳过', '已补记')) or text.endswith(('已记', '已收')):
        return 'ok'
    if text.startswith(('暂无目标', '定位中', '等待定位')):
        return 'search'
    if '密码' in text:
        return 'code'
    if math.hypot(dx, dy) < 2:
        return 'near'
    return 'normal'


def icon_kind(text: str, dx: float, dy: float) -> str:
    if text.startswith('您已进入 '):
        return 'area'
    if text.startswith(('已记录', '已自动记录', '已撤销', '顺路跳过', '已补记')) or text.endswith(('已记', '已收')):
        return 'ok'
    if text.startswith(('暂无目标', '定位中', '等待定位')):
        return 'search'
    if math.hypot(dx, dy) < 2:
        return 'near'
    return 'arrow'


@lru_cache(maxsize=2)
def _title_layer(scale: float, title: str, success: bool, field: int) -> Image.Image:
    ui = Island(scale)
    p = ui.p
    extra = field + p(23) if field else 0
    limit = p(WIDTH) - p(46) - p(4) - p(15) - extra
    span = min(limit, math.ceil(font(p(14), True).getlength(title)) + 1)
    im = Image.new('RGBA', (p(4) + span + extra + p(15), p(HEAD_H)))
    d = ImageDraw.Draw(im)
    ui.label(d, 4, 21, title, 14, EMERALD_HI if success else TEXT, True, limit=span / scale)
    if field:
        x = p(4) + span + p(11)
        d.line((x, p(15), x, p(29)), (241, 244, 255, 43), max(1, p(.8)))
    return im


@lru_cache(maxsize=8)
def _height_badge(scale: float, value: str) -> Image.Image:
    ui = Island(scale)
    p = ui.p
    im = render_surface(p(42), p(19), p(9.5), (157, 185, 213, 31),
                        outline=(201, 221, 245, 35), stroke=max(1, p(.65))).copy()
    ui.label(ImageDraw.Draw(im), 21, 9, value, 11, '#cad7e4', True, 'mm', 38)
    return im


@lru_cache(maxsize=1)
def _header_text(scale: float, text: str, kind: str) -> Image.Image:
    ui = Island(scale)
    p = ui.p
    title, _, value = text.partition('   ')
    main, _, diff = value.rpartition(' ')
    badge = _height_badge(scale, diff) if diff.startswith(('↑', '↓')) else None
    value = main if badge else value
    metric = DISTANCE.fullmatch(value)
    if metric:
        # 微软雅黑的数字等宽。单独固定数值栏和角标宽度，跨 9/10、99/100 米时标题也不动。
        route, approx, digits = metric.groups()
        field = p(74 if route else 50 if approx else 46)
    else:
        field = min(p(162), math.ceil(font(p(14), True).getlength(value))) if value else 0
    field += p(50) if badge else 0
    title_im = _title_layer(scale, title, kind == 'ok', field)
    if not field:
        return title_im
    im = title_im.copy()
    d = ImageDraw.Draw(im)
    right = im.width - p(15)
    accent = AMBER_HI if '密码' in title else EMERALD_HI if kind == 'near' else TEXT
    if badge:
        im.alpha_composite(badge, (right - badge.width, (im.height - badge.height) // 2))
        right -= p(50)
    if metric:
        if route:
            d.text((im.width - p(15) - field, p(21.5)), route, '#b9bfca', font=font(p(12), True), anchor='lm')
        number = digits + '米' if route else approx + digits + '米'
        px = p(15 if len(number) <= 4 else 12)
        d.text((right, p(21)), number, accent, font=font(px, True), anchor='rm')
    else:
        ui.label(d, right / scale, 21, value, 14, accent, True, 'rm', 162)
    return im


class Island:
    def __init__(self, scale: float):
        self.scale = scale

    def p(self, v: float) -> int:
        return round(v * self.scale)

    def panel(self, im: Image.Image, top: int, bottom: int) -> None:
        p = self.p
        x, y, end = p(INSET), p(top), p(bottom)
        w, edge = im.width - 2 * x, min(p(RADIUS) + 2, (end - y - 1) // 2)
        # 卡片随任务行数变化，只缓存圆角两端，不为每种高度常驻一整张底图。
        liner = render_surface(w, edge * 2 + 1, p(RADIUS), (206, 220, 247, 10),
                               outline=(233, 241, 255, 22), stroke=max(1, p(.75)))
        im.paste(liner.crop((0, 0, w, edge)), (x, y))
        im.paste(liner.crop((0, edge + 1, w, liner.height)), (x, end - edge))
        strip = liner.crop((0, edge, w, edge + 1))
        im.paste(strip.resize((w, end - y - edge * 2), Image.Resampling.NEAREST), (x, y + edge))

    def chip(self, im: Image.Image, cx: float, cy: float, width: float, active: bool = False) -> None:
        p = self.p
        face = render_surface(p(width), p(20), p(6.5),
                              (233, 189, 111, 44) if active else (213, 226, 250, 25),
                              outline=(251, 211, 142, 72) if active else (227, 237, 255, 38),
                              fill_bottom=(224, 176, 106, 21) if active else (194, 211, 241, 10),
                              stroke=max(1, p(.75)))
        im.alpha_composite(face, (p(cx) - face.width // 2, p(cy) - face.height // 2))

    def area_body(self, boxes: tuple[int, int] | None, tasks: tuple[int, int]) -> Image.Image:
        p = self.p
        im = Image.new('RGBA', (p(WIDTH), p(84)))
        self.panel(im, 0, 76)
        d = ImageDraw.Draw(im)
        d.line((p(WIDTH / 2), p(19), p(WIDTH / 2), p(57)), (255, 255, 255, 26), max(1, p(.8)))
        for i, (title, counts) in enumerate((('本区宝箱', boxes), ('本区任务', tasks))):
            x = INSET + i * CARD_W / 2
            done, total = counts or (0, 0)
            if counts is None:
                percent, value, note = 0, '—', '宝箱已隐藏'
            elif not total:
                percent, value, note = 100, '—', '本区暂无'
            elif done == total:
                percent, value, note = 100, '100%', '已全部完成'
            else:
                percent = min(99, max(int(done > 0), round(100 * done / total)))
                value, note = f'{percent}%', f'剩余 {total - done}'
            ring = activity_ring(p(62), percent, bool(i))
            im.alpha_composite(ring, (p(x + 11), p(7)))
            tint = EMERALD_HI if i else AMBER_HI
            self.label(d, x + 42, 37, value, 14 if len(value) == 4 else 16, tint if counts else DIM, True, 'mm')
            self.label(d, x + 81, 27, title, 13.5, TEXT, True)
            self.label(d, x + 81, 48, note, 11.5, tint if total and done == total else DIM)
        return im

    def label(self, d, x, y, text, size=13, color=TEXT, bold=False, anchor='lm', limit=320):
        f = font(self.p(size), bold)
        if len(text) * size > limit and f.getlength(text) > self.p(limit):
            while text and f.getlength(text + '…') > self.p(limit):
                text = text[:-1]
            text += '…'
        d.text((self.p(x), self.p(y)), text, color, font=f, anchor=anchor)

    def wrap_lines(self, text: str, size: float, bold: bool, limit: float, max_lines: int = 2) -> list[str]:
        """按像素宽度自然折行，最多 max_lines 行，防止长攻略/任务线索后半句被截断。"""
        f = font(self.p(size), bold)
        px_limit = self.p(limit)
        if not text or f.getlength(text) <= px_limit:
            return [text]
        lines: list[str] = []
        rest = text
        while rest and len(lines) < max_lines:
            if f.getlength(rest) <= px_limit:
                lines.append(rest)
                rest = ''
                break
            if len(lines) == max_lines - 1:
                cut = rest
                while cut and f.getlength(cut + '…') > px_limit:
                    cut = cut[:-1]
                lines.append((cut or rest[:1]) + '…')
                rest = ''
                break
            lo, hi = 1, len(rest)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if f.getlength(rest[:mid]) <= px_limit:
                    lo = mid
                else:
                    hi = mid - 1
            lines.append(rest[:lo])
            rest = rest[lo:].lstrip()
        return lines or [text]

    def header_parts(
        self,
        text: str,
        dx: float,
        dy: float,
        angle_override: float | None = None,
    ) -> tuple[Image.Image, Image.Image | None, int, str]:
        """分离渲染左侧徽章与右侧文字层：切目标时仅交叉淡入文字，徽章原地稳如泰山不重影。"""
        p = self.p
        kind = icon_kind(text, dx, dy)
        angle = 0
        if kind == 'arrow':
            angle = round(angle_override if angle_override is not None else math.degrees(math.atan2(dx, -dy))) % 360
        badge = icon(p(HEAD_H), angle, kind)
        if not text:
            return badge, None, badge.width, kind
        # 极小窗口只压缩顶栏上下留白，保留字宽和高度角标的可读尺寸。
        text_im = _header_text(max(.75, self.scale), text, kind)
        if text_im.height > badge.height:
            top = (text_im.height - badge.height) // 2
            text_im = text_im.crop((0, top, text_im.width, top + badge.height))
        return badge, text_im, p(46) + text_im.width, kind

    def header(self, text: str, dx: float, dy: float, angle_override: float | None = None) -> Image.Image:
        badge, text_im, width, _ = self.header_parts(text, dx, dy, angle_override)
        if text_im is None:
            return badge
        im = Image.new('RGBA', (width, badge.height), (0, 0, 0, 0))
        im.paste(badge, (self.p(4), 0), badge)
        im.alpha_composite(text_im, (self.p(46), 0))
        return im

    def rail(self, head: Image.Image, text: str, width: int, height: int, mood: str = 'normal',
             bg_alpha: float = 1.0) -> Image.Image:
        p = self.p
        rad = min(width // 3, p(16))
        bg_k = max(0.35, min(1.0, float(bg_alpha)))
        top_a = round(242 * bg_k)
        bot_a = round(248 * bg_k)
        out_top = (92, 224, 140, 118) if mood in ('ok', 'near') else (219, 185, 118, 92)
        im = render_surface(
            width,
            height,
            rad,
            fill=(9, 15, 15, top_a) if mood in ('ok', 'near') else (12, 13, 17, top_a),
            fill_bottom=(3, 4, 7, bot_a),
            outline=out_top,
            outline_bottom=(255, 255, 255, 32),
            glint=(255, 255, 255, 42),
            stroke=max(1, p(1)),
            depth_lip=1,
            shadow_rgba=(4, 6, 12, 130),
        ).copy()
        glow = aura_glow(max(24, min(width, p(HEAD_H))), mood)
        gw, gh = min(glow.width, width), min(glow.height, height)
        if gw > 2 and gh > 2:
            mask = Image.new('L', (gw, gh), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), rad, fill=255)
            clipped = Image.new('RGBA', (gw, gh), (0, 0, 0, 0))
            clipped.paste(glow.crop((0, 0, gw, gh)), (0, 0), mask)
            im.alpha_composite(clipped, (0, 0))
        d = ImageDraw.Draw(im)
        x = width / self.scale / 2
        z = height / self.scale
        title, _, value = text.partition('   ')
        area, _, title = title.rpartition(' · ')
        bh = head.height
        arrow = head.crop((p(4), 0, min(head.width, p(4) + bh), bh))
        im.alpha_composite(arrow, ((width - arrow.width) // 2, p(4)))
        for y, line, color in ((.34, area, DIM), (.49, title, TEXT), (.63, value.split('  ')[0], AMBER_HI)):
            self.label(d, x, z * y, line, min(12, x * .4), color, True, 'mm', x * 2 - 4)
        div = render_divider(max(20, width - p(16)), max(3, p(5)), mode='dark')
        im.alpha_composite(div, ((width - div.width) // 2, height - p(27)))
        self.label(d, x, z - 13, '−', 16, DIM, anchor='mm')
        return im

    @staticmethod
    def map_rows(r) -> list:
        rows = r.boxes[:3]
        if r.atlas.entry:
            dist, dx, dy = offset(r.fix, r.atlas.entry)
            return [(dist, rows[0][1], dx, dy)]
        return rows

    def map_layout(self, r, rows: list) -> tuple[tuple[int,int],tuple,list,float]:
        fix, p = r.fix, self.p
        w, h = p(CARD_W), p(140)
        angle = math.radians(fix.angle)
        c, s = math.cos(angle), math.sin(angle)
        n = rows[0][1]
        zone = zones(n, r.book.log.step(n)) if n in QUESTS and not r.atlas.entry else []
        points = [(c * (x - fix.x) - s * (y - fix.y), s * (x - fix.x) + c * (y - fix.y)) for x, y in zone]
        span = max([rows[0][0], 10] + [math.hypot(x, y) for x, y in points + r.walk])
        zoom = p(55) / span
        k = 2 / zoom
        coeff = (k * c, k * s, 2 * fix.x - k * (c * w + s * h) / 2, -k * s, k * c, 2 * fix.y + k * (s * w - c * h) / 2, 0, 0)
        return (w, h), coeff, points, zoom

    def map_image(self, r, rows: list) -> Image.Image:
        p = self.p
        (w, h), coeff, points, zoom = self.map_layout(r, rows)
        im = r.streets.transform((w, h), Image.Transform.PERSPECTIVE, coeff,
                                 Image.Resampling.BILINEAR, fillcolor=BG)
        d = ImageDraw.Draw(im, 'RGBA')
        d.rectangle((0, 0, w, h), (10, 12, 18, 30))
        center = w // 2, h // 2

        def xy(x, y):
            return round(w / 2 + x * zoom), round(h / 2 + y * zoom)

        if points:
            d.polygon([xy(*v) for v in points], (236, 201, 132, 38), AMBER, max(1, p(1.8)))
        goal = xy(*rows[0][2:4])
        route = [xy(*v) for v in r.walk] or [center, goal]
        d.line(route, (10, 12, 18, 210), max(2, p(4.5)), joint='curve')
        d.line(route, AMBER_HI, max(1, p(2.1)), joint='curve')
        if r.walk:
            for a, b in (route[:2], route[-2:]):
                d.line([a, b], (185, 190, 205, 196), max(1, p(1.8)))
        used = [goal, center]
        for i in reversed(range(len(rows))):
            x, y = xy(*rows[i][2:4])
            if i and (min(x, y, w - x, h - y) < p(12) or any(math.dist((x, y), v) < p(23) for v in used)):
                continue
            used.append((x, y))
            if not i and math.dist(goal, center) < p(19):
                d.ellipse((x - p(10), y - p(10), x + p(10), y + p(10)), outline=AMBER, width=max(1, p(2.2)))
                continue
            r_dot = p(10.5)
            d.ellipse((x - r_dot, y - r_dot, x + r_dot, y + r_dot), TEXT if i else AMBER, INK, max(1, p(1.5)))
            d.text((x, y), str(i + 1), INK, font=font(p(12), True), anchor='mm')
        x, y = center
        # 中心向上 56° 柔光朝向视野锥，帮助眼睛在刚展开时立刻建立朝向感
        for rad_f, alpha in ((34, 18), (24, 28), (15, 40)):
            cr = p(rad_f)
            d.pieslice((x - cr, y - cr, x + cr, y + cr), 242, 298, fill=(246, 223, 168, alpha))
        d.ellipse((x - p(10), y - p(10), x + p(10), y + p(10)), fill=(255, 255, 255, 56))
        d.polygon([(x, y - p(9.2)), (x - p(3.8), y - p(3.2)), (x + p(3.8), y - p(3.2))], fill='#ffffff')
        d.ellipse((x - p(5.6), y - p(5.6), x + p(5.6), y + p(5.6)), '#ffffff', INK, max(1, p(1.6)))
        return round_image(im, p(RADIUS), border=(255, 255, 255, 38))

    def nearby(self, r, im, d) -> int:
        p = self.p
        rows = self.map_rows(r)
        scene = self.map_image(r, rows)
        im.alpha_composite(scene, (p(INSET), p(4)))
        spot = r.plan.spots[rows[0][1]]
        self.label(d, 18, 160, r.areas[spot.area], 12.5, DIM, True)
        entry = ENTRIES.get(r.atlas.entry)
        x, y = (entry['x'], entry['y']) if entry else (spot.x, spot.y)
        title = '入口' if entry else '目标'
        self.label(d, WIDTH - 18, 160, f'{title}   {int(x * 2)}, {int(y * 2)}', 12.5, '#e2e5ee', True, 'rm')
        self.panel(im, 174, 177 + len(rows) * 33)
        for i, (dist, n, *_) in enumerate(rows):
            y = 191 + i * 33
            self.chip(im, 35, y, 25, i == 0)
            color = TEXT if i == 0 else '#dce0ea'
            name = '地下入口' if r.atlas.entry else r.plan.spots[n].name
            key = r.atlas.entry or INFO.get(n, {}).get('id', '')
            self.label(d, 35, y - .5, f'{i + 1:02}', 11, AMBER_HI if i == 0 else DIM, True, 'mm')
            self.label(d, 56, y, name, 13.5, color, True, limit=132)
            self.label(d, 196, y, key, 11.5, DIM, True, limit=66)
            value = distance(length_of(r.walk)) if i == 0 and r.walk else distance(dist)
            self.label(d, WIDTH - 25, y, value, 13, AMBER_HI if i == 0 else DIM, True, 'rm')
        return 184 + len(rows) * 33

    def details(self, r, im, d) -> int:
        p = self.p
        n = r.boxes[0][1]
        s = r.plan.spots[n]
        info = INFO.get(n, {})
        key = r.atlas.entry or info.get('id', '')
        self.label(d, 24, 14, r.areas[s.area] + '   ·   ' + key if key else r.areas[s.area], 12.5, DIM, True)
        y = 36
        step = None
        if n in QUESTS:
            q = QUESTS[n]
            if 'bounds' in q:
                self.label(d, 24, y, '在地图标注范围内查找', 14.0, TEXT, True)
                clue_lines = self.wrap_lines(q['clue'], 13.5, True, 304, 2)
                for idx, ln in enumerate(clue_lines):
                    self.label(d, 24, y + 26 + idx * 19, ln, 13.5, '#dce0ea', True, limit=304)
                return y + 36 + len(clue_lines) * 19
            self.label(d, 24, y, '接取    ' + q['role'], 14.0, TEXT, True)
            lines = q['steps']
            step = r.tracker.step if n == r.tracker.current else None
            if step is None:
                step = r.book.log.step(n)
        else:
            try:
                pic = photo(key, p(CARD_W), p(172)) if key else None
            except OSError:
                pic = None
            if pic:
                framed = round_image(pic, p(RADIUS), border=(255, 255, 255, 38))
                im.alpha_composite(framed, ((im.width - framed.width) // 2, p(28)))
                y += round(framed.height / self.scale) + 14
            if r.atlas.entry:
                self.label(d, 24, y, '先去入口 ' + key + '   ·   ' + FLOORS[info['floor']]['label'], 14.0, AMBER_HI, True)
                return y + 26
            other = r.plan.mechanisms.get(n)
            if other and other not in r.done:
                s = r.plan.spots[other]
            if s.name not in GUIDES:
                level = relative(r.atlas.reference, n)
                clue = f'比参照点{level}' if level and level != '大致同高' else ''
                tip = info.get('hint') or s.tip or clue or f'目标坐标    {int(s.x * 2)}, {int(s.y * 2)}'
                text = '开箱密码    ' + s.code if s.code else tip
                tip_lines = self.wrap_lines(text, 14.0, True, 304, 2)
                for idx, ln in enumerate(tip_lines):
                    self.label(d, 24, y + idx * 20, ln, 14.0, AMBER_HI, True, limit=304)
                return y + 10 + len(tip_lines) * 20
            self.label(d, 24, y, s.name, 14.5, TEXT, True)
            lines = GUIDES[s.name]
        y += 14
        for i, line in enumerate(lines):
            active = i == step
            wrapped = self.wrap_lines(line, 13.5, True, 278, 2)
            row_h = 26 if len(wrapped) == 1 else 44
            top = y + 2
            cy_first = top + 13
            if active:
                d.rounded_rectangle((p(19), p(top), p(WIDTH - 19), p(top + row_h)), p(9),
                                    fill=(255, 255, 255, 18))
            self.chip(im, 33, cy_first, 20, active)
            self.label(d, 33, cy_first - .5, str(i + 1), 11.5, AMBER_HI if active else DIM, True, 'mm')
            for idx, ln in enumerate(wrapped):
                self.label(d, 50, cy_first + idx * 18, ln, 13.5, TEXT if active else '#e0e4ee', True, limit=278)
            y = top + row_h + 4
        return y + 10

    def _draw_keycaps(self, im: Image.Image, y: int, shared_str: str, items: list[tuple[str, str]]):
        """轻盈半透磨砂键帽。"""
        d = ImageDraw.Draw(im)
        p = self.p
        f_key = font(p(11.5), True)
        f_lbl = font(p(12.0), True)
        tokens: list[tuple[str, str, float]] = []
        if shared_str:
            w_cap = f_key.getlength(shared_str) / self.scale + 12
            tokens.append(('cap', shared_str, w_cap))
            tokens.append(('sep', '+', 10))
        for idx, (kstr, lbl) in enumerate(items):
            w_cap = f_key.getlength(kstr) / self.scale + 12
            w_lbl = f_lbl.getlength(lbl) / self.scale
            add = w_cap + 5 + w_lbl + (12 if idx else 0)
            cur = sum(t[2] for t in tokens)
            if cur + add > CARD_W:
                break
            if idx:
                tokens.append(('gap', '', 12))
            tokens.append(('cap', kstr, w_cap))
            tokens.append(('gap', '', 5))
            tokens.append(('lbl', lbl, w_lbl))

        total_w = sum(t[2] for t in tokens)
        x = (WIDTH - total_w) / 2
        cy = y + 21
        for kind, text, w in tokens:
            if kind == 'cap':
                self.chip(im, x + w / 2, cy, w)
                self.label(d, x + w / 2, cy, text, 11.5, TEXT, True, 'mm')
            elif kind == 'sep':
                self.label(d, x + w / 2, cy, text, 11.0, MUTED, True, 'mm')
            elif kind == 'lbl':
                self.label(d, x, cy, text, 12.0, DIM, True, 'lm')
            x += w

    def scene(self, r) -> Image.Image | None:
        p = self.p
        n = r.boxes[0][1]
        key = r.atlas.entry or INFO.get(n, {}).get('id')
        if not key:
            return None
        try:
            pic = photo(key, p(CARD_W), p(160))
        except OSError:
            return None
        if pic is None:
            return None
        framed = round_image(pic, p(RADIUS), border=(255, 255, 255, 38))
        im = Image.new('RGBA', (p(WIDTH), framed.height + p(36)))
        self.panel(im, 4, round(framed.height / self.scale) + 29)
        im.alpha_composite(framed, ((im.width - framed.width) // 2, p(4)))
        d = ImageDraw.Draw(im)
        y = framed.height / self.scale + 17
        area = r.areas[r.plan.spots[n].area]
        caption = '机关实景' if n < 0 else '宝箱实景'
        if r.atlas.entry:
            caption = '入口 · ' + FLOORS[INFO[n]['floor']]['label']
        elif n > 0:
            level = relative(r.atlas.reference, n)
            if level and level != '大致同高':
                caption = '比参照点' + level
        self.label(d, 25, y, area + '  ·  ' + key, 12.5, TEXT, True, limit=152)
        self.label(d, WIDTH - 25, y, caption, 12.5, '#d8dce6', True, anchor='rm', limit=145)
        return im

    def quest_body(self, r) -> Image.Image:
        q = QUESTS[r.tracker.current]
        step = r.tracker.step
        steps = q['steps']
        if step is None:
            rows = [(str(i + 1), line) for i, line in enumerate(steps)]
        else:
            rows = [('当前', steps[step])]
            if step + 1 < len(steps):
                rows.append(('接着', steps[step + 1]))
        p = self.p
        laid: list[tuple[str, list[str], bool, float]] = []
        total_h = 36
        for i, (tag, line) in enumerate(rows):
            active = step is not None and i == 0
            size = 13.5 if font(p(13.5), True).getlength(line) <= p(268) else 13.0
            wrapped = self.wrap_lines(line, size, True, 268, 2)
            laid.append((tag, wrapped, active, size))
            total_h += 28 if len(wrapped) == 1 else 46
        im = Image.new('RGBA', (p(WIDTH), p(total_h + 10)))
        self.panel(im, 0, total_h + 2)
        d = ImageDraw.Draw(im)
        caption = '已识别任务名，步骤待确认' if step is None else '游戏内追踪'
        self.label(d, 24, 15, q['kind'] + '  ·  ' + caption, 12.0, DIM, True)
        y = 44
        for tag, wrapped, active, size in laid:
            self.chip(im, 38, y, 34, active)
            self.label(d, 38, y - .5, tag, 11.5, AMBER_HI if active else DIM, True, 'mm')
            for idx, ln in enumerate(wrapped):
                self.label(d, 62, y + idx * 18, ln, size, TEXT, True, limit=268)
            y += 28 if len(wrapped) == 1 else 46
        return im

    def body(self, r, mode: str) -> Image.Image | None:
        if mode == 'area':
            boxes, tasks = r.play.area_progress
            return self.area_body(boxes if r.pad.chests else None, tasks)
        if mode == 'quest':
            return self.quest_body(r)
        if mode == 'scene':
            return self.scene(r)
        p = self.p
        im = Image.new('RGBA', (p(WIDTH), p(620)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        y = self.nearby(r, im, d) if mode == 'map' else self.details(r, im, d)
        if mode == 'detail':
            content = im.crop((0, 0, im.width, p(y)))
            im = Image.new('RGBA', (p(WIDTH), p(y + 42)))
            self.panel(im, 0, y - 6)
            im.alpha_composite(content)
        else:
            im = im.crop((0, 0, im.width, p(y + 42)))
        other = ('detail', '攻略') if mode == 'map' else ('map', '地图')
        keys = r.pad.keys
        actions = [(mode, '收起'), other, ('skip', '换目标')]
        actions = [(keys[a], label) for a, label in actions if keys[a]]
        device = r.play.active_device() if hasattr(r.play, 'active_device') else r.play.device
        if device == '键鼠':
            actions = [(t[k], label) for k, label in ((mode, '收起'), other, ('skip', '换目标'))
                       for t in r.pad.bindings.values() if t[k]]
            keyname = key_name
        else:
            def keyname(mask):
                return describe(mask).replace(' ', '')
        shared = 0
        if len(actions) > 1 and device == '手柄':
            shared = actions[0][0]
            for mask, _ in actions[1:]:
                shared &= mask
        shared_str = keyname(shared) if shared else ''
        pairs = [(keyname(mask ^ shared), label) for mask, label in actions]
        self._draw_keycaps(im, y, shared_str, pairs)
        return im
