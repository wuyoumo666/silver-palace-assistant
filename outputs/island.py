"""游戏内灵动岛。只在目标或画面变化时绘制，开合时复用图层。"""
from functools import lru_cache
import math
from PIL import Image, ImageDraw, ImageFont, ImageOps
from atlas_data import INFO, FLOORS, ENTRIES, offset
from atlas_panel import GUIDES
from gamepad import describe, key_name
from locator import BASE
from navigation import distance
from roads import length_of
from quests import QUESTS, zones
from theme import BG, TEXT, MINT, MINT_HI, GOLD, GOLD_HI, DIM, MUTED, INK, round_image, render_divider

EDGE = (255, 250, 240, 28)
KEYCAP_BG = (38, 40, 48, 228)
KEYCAP_EDGE = (145, 142, 138, 125)
WIDTH = 344


@lru_cache(maxsize=24)
def font(px: int, bold: bool):
    return ImageFont.truetype('msyhbd.ttc' if bold else 'msyh.ttc', max(8, px))


@lru_cache(maxsize=2)
def photo(key: str, width: int, height: int):
    for folder in ('atlas', 'puzzles'):
        path = BASE / folder / (key + '.webp')
        if path.exists():
            with Image.open(path) as im:
                return ImageOps.contain(im.convert('RGB'), (width, height), Image.Resampling.LANCZOS)


@lru_cache(maxsize=48)
def icon(size: int, angle: int, kind: str):
    """4x 超采样矢量图标，边缘无锯齿且带细腻层次。"""
    s = 4
    n = max(16, size) * s
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    p = lambda x: round(x * n / 40)

    if kind == 'ok':
        # 柔雾香槟光晕 + 温润徽章 + 清脆对勾
        d.ellipse((p(6.5), p(6.5), p(33.5), p(33.5)), fill=(217, 194, 152, 34))
        d.ellipse((p(9), p(9), p(31), p(31)), fill=GOLD, outline=GOLD_HI, width=max(1, p(1)))
        d.line([p(i) for i in (14.2, 20.4, 18.2, 24.4, 26.2, 16.0)], INK, max(2, p(2.5)), joint='curve')
    elif kind == 'search':
        d.ellipse((p(8.5), p(8.5), p(31.5), p(31.5)), outline=(217, 194, 152, 58), width=max(1, p(1.3)))
        d.ellipse((p(11.5), p(11.5), p(28.5), p(28.5)), outline=GOLD, width=max(2, p(1.9)))
        for deg in (0, 90, 180, 270):
            rad = math.radians(deg)
            d.line((p(20 + 9.5 * math.cos(rad)), p(20 + 9.5 * math.sin(rad)),
                    p(20 + 13.0 * math.cos(rad)), p(20 + 13.0 * math.sin(rad))), GOLD_HI, max(1, p(1.3)))
        d.ellipse((p(17.6), p(17.6), p(22.4), p(22.4)), fill=GOLD_HI)
    elif kind == 'near':
        d.ellipse((p(6), p(6), p(34), p(34)), fill=(217, 194, 152, 30))
        d.ellipse((p(8.8), p(8.8), p(31.2), p(31.2)), outline=(18, 19, 23, 210), width=max(2, p(4.2)))
        d.ellipse((p(9.6), p(9.6), p(30.4), p(30.4)), outline=GOLD, width=max(2, p(2.2)))
        d.ellipse((p(15.4), p(15.4), p(24.6), p(24.6)), fill=GOLD_HI, outline=(18, 19, 23, 220), width=max(1, p(1.0)))
        d.ellipse((p(18.2), p(18.2), p(21.8), p(21.8)), fill='#faf7f2')
    else:
        # 温润低饱和香槟双面指针
        c, sn = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        shape = ((0, -14.8), (-10.6, 11.4), (0, 6.2), (10.6, 11.4))
        pts = [(p(20 + x * c - y * sn), p(20 + x * sn + y * c)) for x, y in shape]
        d.line(pts + [pts[0]], (16, 17, 21, 215), max(2, p(3.6)), joint='curve')
        d.polygon(pts, fill='#ecc984')
        d.polygon([pts[0], pts[2], pts[3]], fill='#faeccb')
        d.line([pts[0], pts[2]], '#c9a664', max(1, p(0.85)))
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
        accent = GOLD_HI if close and '密码' not in title else GOLD
        extra = font(p(14.5), True).getlength(value) / self.scale + 25 if value else 0
        space = min(WIDTH - 62 - extra, font(p(13.5), True).getlength(title) / self.scale + 2)
        width = 62 + space + extra
        im = Image.new('RGBA', (p(width), p(40)), (0, 0, 0, 0))
        im.paste(arrow, (p(4), 0), arrow)
        d = ImageDraw.Draw(im)
        self.label(d, 44, 19.5, title, 13.5, GOLD_HI if success else TEXT, True, limit=space)
        if value:
            x = 44 + space + 11
            d.line((p(x), p(13), p(x), p(27)), (255, 255, 255, 42), max(1, p(1)))
            self.label(d, width - 16, 19.5, value, 14.5, accent, True, 'rm')
        return im

    def rail(self, head: Image.Image, text: str, width: int, height: int) -> Image.Image:
        p = self.p
        im = Image.new('RGBA',(width,height))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0,0,width-1,height-1),min(width//3,p(15)),
                            fill=(25,26,32,242),outline=(176,153,118,204))
        x = width/self.scale/2
        z = height/self.scale
        title,_,value = text.partition('   ')
        area,_,title = title.rpartition(' · ')
        arrow = head.crop((p(4),0,p(44),p(40)))
        im.alpha_composite(arrow,((width-arrow.width)//2,p(3)))
        for y,line,color in ((.33,area,GOLD),(.48,title,TEXT),(.62,value.split('  ')[0],GOLD_HI)):
            self.label(d,x,z*y,line, min(12,x*.4),color,True,'mm',x*2-4)
        d.line((p(8),height-p(25),width-p(8),height-p(25)),EDGE)
        self.label(d,x,z-13,'−',16,DIM,anchor='mm')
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
        d.rectangle((0, 0, w, h), (12, 13, 16, 48))
        center = w // 2, h // 2

        def xy(x, y):
            return round(w / 2 + x * zoom), round(h / 2 + y * zoom)

        if points:
            d.polygon([xy(*v) for v in points], (244, 199, 107, 40), GOLD, max(1, p(1.8)))
        goal = xy(*rows[0][2:4])
        route = [xy(*v) for v in r.walk] or [center, goal]
        # 三层柔和发光路线
        d.line(route, (10, 16, 24, 210), max(2, p(4.5)), joint='curve')
        d.line(route, (244, 199, 107, 90), max(2, p(3.2)), joint='curve')
        d.line(route, GOLD, max(1, p(2.0)), joint='curve')
        if r.walk:
            for a, b in (route[:2], route[-2:]):
                d.line([a, b], (158, 178, 198, 200), max(1, p(1.8)))
        used = [goal, center]
        for i in reversed(range(len(rows))):
            x, y = xy(*rows[i][2:4])
            if i and (min(x, y, w - x, h - y) < p(12) or any(math.dist((x, y), v) < p(23) for v in used)):
                continue
            used.append((x, y))
            if not i and math.dist(goal, center) < p(19):
                d.ellipse((x - p(13), y - p(13), x + p(13), y + p(13)), outline=(244, 199, 107, 90), width=max(1, p(3)))
                d.ellipse((x - p(10), y - p(10), x + p(10), y + p(10)), outline=GOLD, width=max(1, p(2.2)))
                continue
            r_dot = p(10.5)
            if not i:
                d.ellipse((x - p(13.5), y - p(13.5), x + p(13.5), y + p(13.5)), fill=(244, 199, 107, 56))
            d.ellipse((x - r_dot, y - r_dot, x + r_dot, y + r_dot), TEXT if i else GOLD, INK, max(1, p(1.5)))
            d.text((x, y), str(i + 1), INK, font=font(p(12), True), anchor='mm')
        x, y = center
        d.ellipse((x - p(10), y - p(10), x + p(10), y + p(10)), fill=(235, 240, 248, 62))
        d.ellipse((x - p(5.8), y - p(5.8), x + p(5.8), y + p(5.8)), '#f0f3f8', INK, max(1, p(1.8)))
        d.ellipse((x - p(2), y - p(2), x + p(2), y + p(2)), GOLD)
        return round_image(im, p(11), border=(255, 245, 224, 58), corners=True)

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
        self.label(d, 327, 152, f'{title}   {int(x * 2)}, {int(y * 2)}', 11.5, MINT, True, 'rm')
        for i, (dist, n, *_) in enumerate(rows):
            y = 183 + i * 31
            if i == 0:
                d.rounded_rectangle((p(14), p(y - 13), p(330), p(y + 13)), p(7),
                                    fill=(217, 194, 152, 20), outline=(217, 194, 152, 46), width=max(1, p(1)))
            color = GOLD if i == 0 else TEXT
            name = '地下入口' if r.atlas.entry else r.plan.spots[n].name
            key = r.atlas.entry or INFO.get(n, {}).get('id', '')
            self.label(d, 22, y, f'0{i + 1}', 11.5, GOLD if i == 0 else MUTED, True)
            self.label(d, 49, y, name, 12.5, color, i == 0, limit=135)
            self.label(d, 193, y, key, 10.5, DIM, limit=65)
            value = distance(length_of(r.walk)) if i == 0 and r.walk else distance(dist)
            self.label(d, 322, y, value, 12.5, color, True, 'rm')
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
                self.label(d, 17, y, '在地图标注范围内查找', 13, MINT, True)
                self.label(d, 17, y + 28, q['clue'])
                return y + 50
            self.label(d, 17, y, '接取    ' + q['role'], 13, MINT, True)
            lines = q['steps']
            step = r.tracker.step if n == r.tracker.current else None
            if step is None:
                step = r.book.log.step(n)
        else:
            pic = photo(key, p(316), p(168)) if key else None
            if pic:
                framed = round_image(pic, p(10), border=(255, 245, 224, 58), corners=True)
                im.alpha_composite(framed, ((im.width - framed.width) // 2, p(25)))
                y += round(framed.height / self.scale) + 12
            if r.atlas.entry:
                self.label(d, 17, y, '先去入口 ' + key + '   ·   ' + FLOORS[info['floor']]['label'], 13, GOLD, True)
                return y + 22
            other = r.plan.mechanisms.get(n)
            if other and other not in r.done:
                s = r.plan.spots[other]
            if s.name not in GUIDES:
                tip = info.get('hint') or s.tip or f'目标坐标    {int(s.x * 2)}, {int(s.y * 2)}'
                self.label(d, 17, y, '开箱密码    ' + s.code if s.code else tip, 13.5, GOLD, True, limit=310)
                return y + 22
            self.label(d, 17, y, s.name, 13.5, GOLD, True)
            lines = GUIDES[s.name]
        for i, line in enumerate(lines):
            y += 28
            active = i == step
            if active:
                d.rounded_rectangle((p(14), p(y - 12), p(330), p(y + 12)), p(6),
                                    fill=(244, 199, 107, 26), outline=(244, 199, 107, 78), width=max(1, p(1)))
            d.rounded_rectangle((p(17), p(y - 8.5), p(34), p(y + 8.5)), p(4),
                                fill=(244, 199, 107, 56) if active else (255, 255, 255, 18))
            self.label(d, 25.5, y, str(i + 1), 10.5, GOLD_HI if active else DIM, True, 'mm')
            self.label(d, 42, y, line, 12.5, GOLD_HI if active else TEXT, active, limit=286)
        return y + 22

    def _draw_keycaps(self, d, y: int, shared_str: str, items: list[tuple[str, str]]):
        """底部快捷键用精致圆角键帽呈现，替代纯文本拼接。"""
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
                # 轻盈柔和的半透磨砂键帽胶囊
                d.rounded_rectangle((p(x), p(cy - 9.2), p(x + w), p(cy + 9.2)), p(5.5),
                                    fill=(50, 51, 60, 215), outline=(146, 142, 136, 92), width=max(1, p(1)))
                self.label(d, x + w / 2, cy, text, 10.5, TEXT, True, 'mm')
            elif kind == 'sep':
                self.label(d, x + w / 2, cy, text, 10.5, MUTED, True, 'mm')
            elif kind == 'lbl':
                self.label(d, x, cy, text, 11, DIM, False, 'lm')
            x += w

    def scene(self, r) -> Image.Image | None:
        p = self.p
        n = r.boxes[0][1]
        key = INFO.get(n, {}).get('id')
        if not key:
            return None
        try:
            pic = photo(key, p(300), p(168))
        except OSError:
            return None
        if pic is None:
            return None
        framed = round_image(pic, p(10), border=(255, 245, 224, 58), corners=True)
        im = Image.new('RGBA', (p(328), framed.height + p(34)))
        im.alpha_composite(framed, ((im.width - framed.width) // 2, 0))
        d = ImageDraw.Draw(im)
        y = framed.height / self.scale + 16
        area = r.areas[r.plan.spots[n].area]
        self.label(d, 17, y, area + '  ·  ' + key, 11.5, GOLD, True)
        self.label(d, 311, y, '机关实景' if n < 0 else '宝箱实景', 11.5, DIM, anchor='rm')
        return im

    def body(self, r, mode: str) -> Image.Image | None:
        if mode == 'scene':
            return self.scene(r)
        p = self.p
        im = Image.new('RGBA', (p(WIDTH), p(410)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        y = self.nearby(r, im, d) if mode == 'map' else self.details(r, im, d)
        div = render_divider(p(312), p(9), diamond=True)
        im.alpha_composite(div, (p(16), p(y - 4)))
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
