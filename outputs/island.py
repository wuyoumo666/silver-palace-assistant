"""游戏内 Cult UI 风格纯黑圆润灵动岛。只在目标或画面变化时绘制，开合时复用图层。"""
from functools import lru_cache
import math
from PIL import Image, ImageDraw, ImageFont, ImageOps
from atlas_data import INFO, FLOORS, ENTRIES, offset, relative, picture_path
from atlas_panel import GUIDES
from gamepad import describe, key_name
from navigation import distance
from ui_font import FALLBACK
from roads import length_of
from quests import QUESTS, zones
from theme import round_image, render_divider

# 游戏内灵动岛：Cult UI 圆润胶囊造型 + 柔雾深灰香槟金配色
BG = '#16171b'
TEXT = '#e5e3de'
DIM = '#999792'
MUTED = '#6d6c68'
EMERALD = '#94c9ae'
EMERALD_HI = '#b8e0cb'
AMBER = '#ecc984'
AMBER_HI = '#faeccb'
INK = '#1b1a17'
EDGE = (217, 194, 152, 34)
WIDTH = 344


@lru_cache(maxsize=24)
def font(px: int, bold: bool):
    try:
        return ImageFont.truetype('msyhbd.ttc' if bold else 'msyh.ttc', max(8, px))
    except OSError:
        return ImageFont.truetype(str(FALLBACK) if FALLBACK.exists() else 'arial.ttf',max(8,px))


@lru_cache(maxsize=2)
def photo(key: str, width: int, height: int):
    path = picture_path(key)
    if path.exists():
        with Image.open(path) as im:
            return ImageOps.contain(im.convert('RGB'), (width, height), Image.Resampling.LANCZOS)


@lru_cache(maxsize=48)
def icon(size: int, angle: int, kind: str):
    """4x 超采样极简矢量图标（Cult UI Dynamic Island 风格）。"""
    s = 4
    n = max(16, size) * s
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    p = lambda x: round(x * n / 40)

    if kind == 'ok':
        # Cult UI 招牌清透翡翠绿成功圆徽章
        d.ellipse((p(6.5), p(6.5), p(33.5), p(33.5)), fill=(52, 211, 153, 36))
        d.ellipse((p(9.5), p(9.5), p(30.5), p(30.5)), fill=EMERALD)
        d.line([p(i) for i in (14.4, 20.4, 18.2, 24.2, 26.0, 16.2)], INK, max(2, p(2.5)), joint='curve')
    elif kind == 'search':
        d.ellipse((p(9.5), p(9.5), p(30.5), p(30.5)), outline=(255, 255, 255, 72), width=max(1, p(1.5)))
        d.ellipse((p(12.2), p(12.2), p(27.8), p(27.8)), outline=TEXT, width=max(2, p(1.8)))
        d.ellipse((p(17.8), p(17.8), p(22.2), p(22.2)), fill=TEXT)
    elif kind == 'near':
        d.ellipse((p(6), p(6), p(34), p(34)), fill=(52, 211, 153, 34))
        d.ellipse((p(9.5), p(9.5), p(30.5), p(30.5)), outline=EMERALD, width=max(2, p(2.2)))
        d.ellipse((p(15.6), p(15.6), p(24.4), p(24.4)), fill=EMERALD_HI)
        d.ellipse((p(18.2), p(18.2), p(21.8), p(21.8)), fill='#ffffff')
    else:
        # 温润香槟金双面指针（高清晰且柔和）
        c, sn = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        shape = ((0, -14.8), (-10.6, 11.4), (0, 6.2), (10.6, 11.4))
        pts = [(p(20 + x * c - y * sn), p(20 + x * sn + y * c)) for x, y in shape]
        d.line(pts + [pts[0]], (9, 9, 11, 225), max(2, p(3.6)), joint='curve')
        d.polygon(pts, fill=AMBER)
        d.polygon([pts[0], pts[2], pts[3]], fill=AMBER_HI)
        d.line([pts[0], pts[2]], '#cfa866', max(1, p(0.85)))
    return im.resize((size, size), Image.Resampling.LANCZOS)


class Island:
    def __init__(self, scale: float):
        self.scale = scale

    def p(self, v: float) -> int:
        return round(v * self.scale)

    def label(self, d, x, y, text, size=13, color=TEXT, bold=False, anchor='lm', limit=320):
        f = font(self.p(size), bold)
        if len(text) * size > limit and f.getlength(text) > self.p(limit):
            while text and f.getlength(text + '…') > self.p(limit):
                text = text[:-1]
            text += '…'
        d.text((self.p(x), self.p(y)), text, color, font=f, anchor=anchor)

    def header(self, text: str, dx: float, dy: float, angle_override: float | None = None) -> Image.Image:
        p = self.p
        success = text.startswith(('已记录', '已撤销')) or text.endswith(('已记', '已收'))
        close = math.hypot(dx, dy) < 2
        kind = 'ok' if success else 'near' if close else 'arrow'
        if text.startswith(('暂无目标', '定位中')):
            kind = 'search'
        angle = round(angle_override if angle_override is not None else math.degrees(math.atan2(dx, -dy))) % 360
        arrow = icon(p(40), angle, kind)
        if not text:
            return arrow
        title, _, value = text.partition('   ')
        accent = EMERALD_HI if close and '密码' not in title else AMBER_HI if '密码' in title else '#e4e4e7'
        extra = font(p(14.5), True).getlength(value) / self.scale + 25 if value else 0
        space = min(WIDTH - 62 - extra, font(p(13.5), True).getlength(title) / self.scale + 2)
        width = 62 + space + extra
        im = Image.new('RGBA', (p(width), p(40)), (0, 0, 0, 0))
        im.paste(arrow, (p(4), 0), arrow)
        d = ImageDraw.Draw(im)
        self.label(d, 44, 19.5, title, 13.5, EMERALD_HI if success else TEXT, True, limit=space)
        if value:
            x = 44 + space + 11
            d.line((p(x), p(13), p(x), p(27)), (255, 255, 255, 38), max(1, p(1)))
            self.label(d, width - 16, 19.5, value, 14.5, accent, True, 'rm')
        return im

    def rail(self, head: Image.Image, text: str, width: int, height: int) -> Image.Image:
        p = self.p
        im = Image.new('RGBA', (width, height))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, width - 1, height - 1), min(width // 3, p(16)),
                            fill=(11, 11, 13, 240), outline=(255, 255, 255, 42))
        x = width / self.scale / 2
        z = height / self.scale
        title, _, value = text.partition('   ')
        area, _, title = title.rpartition(' · ')
        arrow = head.crop((p(4), 0, p(44), p(40)))
        im.alpha_composite(arrow, ((width - arrow.width) // 2, p(3)))
        for y, line, color in ((.33, area, DIM), (.48, title, TEXT), (.62, value.split('  ')[0], AMBER_HI)):
            self.label(d, x, z * y, line, min(12, x * .4), color, True, 'mm', x * 2 - 4)
        d.line((p(8), height - p(25), width - p(8), height - p(25)), EDGE)
        self.label(d, x, z - 13, '−', 16, DIM, anchor='mm')
        return im

    def map_image(self, r, rows: list) -> Image.Image:
        fix, p = r.fix, self.p
        w, h = p(316), p(136)
        angle = math.radians(fix.angle)
        c, s = math.cos(angle), math.sin(angle)
        n = rows[0][1]
        zone = zones(n, r.book.log.step(n)) if n in QUESTS and not r.atlas.entry else []
        points = [(c * (x - fix.x) - s * (y - fix.y), s * (x - fix.x) + c * (y - fix.y)) for x, y in zone]
        span = max([rows[0][0], 10] + [math.hypot(x, y) for x, y in points + r.walk])
        zoom = p(53) / span
        k = 2 / zoom
        coeff = (k * c, k * s, 2 * fix.x - k * (c * w + s * h) / 2, -k * s, k * c, 2 * fix.y + k * (s * w - c * h) / 2, 0, 0)
        im = r.streets.transform((w, h), Image.Transform.PERSPECTIVE, coeff,
                                 Image.Resampling.BILINEAR, fillcolor=BG)
        d = ImageDraw.Draw(im, 'RGBA')
        d.rectangle((0, 0, w, h), (9, 9, 11, 46))
        center = w // 2, h // 2

        def xy(x, y):
            return round(w / 2 + x * zoom), round(h / 2 + y * zoom)

        if points:
            d.polygon([xy(*v) for v in points], (236, 201, 132, 36), AMBER, max(1, p(1.8)))
        goal = xy(*rows[0][2:4])
        route = [xy(*v) for v in r.walk] or [center, goal]
        d.line(route, (9, 9, 11, 210), max(2, p(4.5)), joint='curve')
        d.line(route, AMBER, max(1, p(2.1)), joint='curve')
        if r.walk:
            for a, b in (route[:2], route[-2:]):
                d.line([a, b], (180, 180, 190, 200), max(1, p(1.8)))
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
        d.ellipse((x - p(9.5), y - p(9.5), x + p(9.5), y + p(9.5)), fill=(255, 255, 255, 52))
        d.ellipse((x - p(5.6), y - p(5.6), x + p(5.6), y + p(5.6)), '#ffffff', INK, max(1, p(1.6)))
        return round_image(im, p(14), border=(255, 255, 255, 34))

    def nearby(self, r, im, d) -> int:
        p = self.p
        rows = r.boxes[:3]
        if r.atlas.entry:
            dist, dx, dy = offset(r.fix, r.atlas.entry)
            rows = [(dist, rows[0][1], dx, dy)]
        scene = self.map_image(r, rows)
        im.alpha_composite(scene, (p(14), 0))
        spot = r.plan.spots[rows[0][1]]
        self.label(d, 17, 152, r.areas[spot.area], 11.5, DIM)
        entry = ENTRIES.get(r.atlas.entry)
        x, y = (entry['x'], entry['y']) if entry else (spot.x, spot.y)
        title = '入口' if entry else '目标'
        self.label(d, 327, 152, f'{title}   {int(x * 2)}, {int(y * 2)}', 11.5, '#d4d4dc', True, 'rm')
        for i, (dist, n, *_) in enumerate(rows):
            y = 183 + i * 31
            if i == 0:
                d.rounded_rectangle((p(14), p(y - 13), p(330), p(y + 13)), p(9),
                                    fill=(255, 255, 255, 16))
            color = TEXT if i == 0 else '#d4d4dc'
            name = '地下入口' if r.atlas.entry else r.plan.spots[n].name
            key = r.atlas.entry or INFO.get(n, {}).get('id', '')
            self.label(d, 22, y, f'0{i + 1}', 11.5, AMBER if i == 0 else MUTED, True)
            self.label(d, 49, y, name, 12.5, color, i == 0, limit=135)
            self.label(d, 193, y, key, 10.5, DIM, limit=65)
            value = distance(length_of(r.walk)) if i == 0 and r.walk else distance(dist)
            self.label(d, 322, y, value, 12.5, AMBER_HI if i == 0 else DIM, True, 'rm')
        return 173 + len(rows) * 31

    def details(self, r, im, d) -> int:
        p = self.p
        n = r.boxes[0][1]
        s = r.plan.spots[n]
        info = INFO.get(n, {})
        key = r.atlas.entry or info.get('id', '')
        self.label(d, 17, 11, r.areas[s.area] + '   ·   ' + key if key else r.areas[s.area], 11.5, DIM)
        y = 33
        step = None
        if n in QUESTS:
            q = QUESTS[n]
            if 'bounds' in q:
                self.label(d, 17, y, '在地图标注范围内查找', 13, TEXT, True)
                self.label(d, 17, y + 28, q['clue'])
                return y + 50
            self.label(d, 17, y, '接取    ' + q['role'], 13, TEXT, True)
            lines = q['steps']
            step = r.tracker.step if n == r.tracker.current else None
            if step is None:
                step = r.book.log.step(n)
        else:
            try:
                pic = photo(key, p(316), p(168)) if key else None
            except OSError:
                pic = None
            if pic:
                framed = round_image(pic, p(13), border=(255, 255, 255, 34))
                im.alpha_composite(framed, ((im.width - framed.width) // 2, p(25)))
                y += round(framed.height / self.scale) + 12
            if r.atlas.entry:
                self.label(d, 17, y, '先去入口 ' + key + '   ·   ' + FLOORS[info['floor']]['label'], 13, AMBER_HI, True)
                return y + 22
            other = r.plan.mechanisms.get(n)
            if other and other not in r.done:
                s = r.plan.spots[other]
            if s.name not in GUIDES:
                level = relative(r.atlas.reference,n)
                clue = f'比参照点{level}' if level and level!='大致同高' else ''
                tip = info.get('hint') or s.tip or clue or f'目标坐标    {int(s.x * 2)}, {int(s.y * 2)}'
                self.label(d, 17, y, '开箱密码    ' + s.code if s.code else tip, 13.5, AMBER_HI, True, limit=310)
                return y + 22
            self.label(d, 17, y, s.name, 13.5, TEXT, True)
            lines = GUIDES[s.name]
        for i, line in enumerate(lines):
            y += 28
            active = i == step
            if active:
                d.rounded_rectangle((p(14), p(y - 12), p(330), p(y + 12)), p(8),
                                    fill=(255, 255, 255, 18))
            d.rounded_rectangle((p(17), p(y - 8.5), p(34), p(y + 8.5)), p(5),
                                fill=(255, 255, 255, 28) if active else (255, 255, 255, 14))
            self.label(d, 25.5, y, str(i + 1), 10.5, TEXT if active else DIM, True, 'mm')
            self.label(d, 42, y, line, 12.5, TEXT if active else '#d4d4dc', active, limit=286)
        return y + 22

    def _draw_keycaps(self, d, y: int, shared_str: str, items: list[tuple[str, str]]):
        """轻盈半透磨砂键帽。"""
        p = self.p
        f_key = font(p(10.5), True)
        f_lbl = font(p(11), False)
        tokens: list[tuple[str, str, float]] = []
        if shared_str:
            w_cap = f_key.getlength(shared_str) / self.scale + 12
            tokens.append(('cap', shared_str, w_cap))
            tokens.append(('sep', '+', 10))
        for idx, (kstr, lbl) in enumerate(items):
            w_cap = f_key.getlength(kstr) / self.scale + 11
            w_lbl = f_lbl.getlength(lbl) / self.scale
            add = w_cap + 4 + w_lbl + (12 if idx else 0)
            cur = sum(t[2] for t in tokens)
            if cur + add > 316:
                break
            if idx:
                tokens.append(('gap', '', 11))
            tokens.append(('cap', kstr, w_cap))
            tokens.append(('gap', '', 4))
            tokens.append(('lbl', lbl, w_lbl))

        total_w = sum(t[2] for t in tokens)
        x = (WIDTH - total_w) / 2
        cy = y + 20
        for kind, text, w in tokens:
            if kind == 'cap':
                d.rounded_rectangle((p(x), p(cy - 9.2), p(x + w), p(cy + 9.2)), p(6),
                                    fill=(255, 255, 255, 22), outline=(255, 255, 255, 36), width=max(1, p(1)))
                self.label(d, x + w / 2, cy, text, 10.5, TEXT, True, 'mm')
            elif kind == 'sep':
                self.label(d, x + w / 2, cy, text, 10.5, MUTED, True, 'mm')
            elif kind == 'lbl':
                self.label(d, x, cy, text, 11, DIM, False, 'lm')
            x += w

    def scene(self, r) -> Image.Image | None:
        p = self.p
        n = r.boxes[0][1]
        key = r.atlas.entry or INFO.get(n, {}).get('id')
        if not key:
            return None
        try:
            pic = photo(key, p(300), p(168))
        except OSError:
            return None
        if pic is None:
            return None
        framed = round_image(pic, p(13), border=(255, 255, 255, 34))
        im = Image.new('RGBA', (p(328), framed.height + p(34)))
        im.alpha_composite(framed, ((im.width - framed.width) // 2, 0))
        d = ImageDraw.Draw(im)
        y = framed.height / self.scale + 16
        area = r.areas[r.plan.spots[n].area]
        caption = '机关实景' if n < 0 else '宝箱实景'
        if r.atlas.entry:
            caption = '入口 · '+FLOORS[INFO[n]['floor']]['label']
        elif n>0:
            level = relative(r.atlas.reference,n)
            if level and level!='大致同高':
                caption = '比参照点'+level
        self.label(d, 17, y, area + '  ·  ' + key, 11.5, TEXT, True, limit=144)
        self.label(d, 311, y, caption, 11.5, DIM, anchor='rm', limit=146)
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
        im = Image.new('RGBA', (p(WIDTH), p(35 + 27 * len(rows))))
        d = ImageDraw.Draw(im)
        caption = '已识别任务名，步骤待确认' if step is None else '游戏内追踪'
        self.label(d, 17, 12, q['kind'] + '  ·  ' + caption, 11, DIM)
        for i, (tag, line) in enumerate(rows):
            y = 39 + i * 27
            active = step is not None and i == 0
            self.label(d, 17, y, tag, 11, AMBER_HI if active else DIM, True)
            size = 12.5 if font(p(12.5), active).getlength(line) <= p(280) else 12
            self.label(d, 51, y, line, size, TEXT, active, limit=280)
        return im

    def body(self, r, mode: str) -> Image.Image | None:
        if mode == 'quest':
            return self.quest_body(r)
        if mode == 'scene':
            return self.scene(r)
        p = self.p
        im = Image.new('RGBA', (p(WIDTH), p(410)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        y = self.nearby(r, im, d) if mode == 'map' else self.details(r, im, d)
        div = render_divider(p(312), p(5), mode='dark')
        im.alpha_composite(div, (p(16), p(y - 2)))
        other = ('detail', '攻略') if mode == 'map' else ('map', '地图')
        keys = r.pad.keys
        actions = [(mode, '收起'), other, ('skip', '换目标')]
        actions = [(keys[a], label) for a, label in actions if keys[a]]
        if r.play.device == '键鼠':
            actions = [(t[k], label) for k, label in ((mode, '收起'), other, ('skip', '换目标'))
                       for t in r.pad.bindings.values() if t[k]]
            keyname = key_name
        else:
            def keyname(mask):
                return describe(mask).replace(' ', '')
        shared = 0
        if len(actions) > 1 and r.play.device == '手柄':
            shared = actions[0][0]
            for mask, _ in actions[1:]:
                shared &= mask
        shared_str = keyname(shared) if shared else ''
        pairs = [(keyname(mask ^ shared), label) for mask, label in actions]
        self._draw_keycaps(d, y, shared_str, pairs)
        return im.crop((0, 0, im.width, p(y + 40)))
