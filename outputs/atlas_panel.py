from functools import lru_cache
from functools import partial
from textwrap import wrap
import math
from PIL import Image, ImageTk, ImageOps
from atlas_data import INFO, FLOORS, ENTRIES, relative, entry_options, offset
from navigation import distance
from locator import BASE
from theme import BG, PANEL, TEXT, DIM, MINT, GOLD, round_image

GUIDES = {
    '关闭故障电网': ('找电网附近的电激核心和空底座。', '用液银操控搬起核心，对准底座投放。', '检查每个底座，等电网消失再去开箱。'),
    '墙壁上的游戏': ('在墙面前启动游戏，用液银控制小球。', '先看红球的移动路线，等空隙通过。', '避开红球，把小球送进目标区。'),
    '重现街景': ('找追求完美的女仆，查看她的老照片。', '对照照片，找位置不对的物品。', '用液银操控把物品逐个搬回原位。'),
    '重启极锥': ('找齐附近的电胞，先看极锥下方标记。', '按标记确定投放顺序。', '用液银抓取电胞，依次放进对应极锥。'),
    '校准故障灯具': ('先找附近仍能亮的灯具。', '把菲涅尔光釜放到亮灯附近。', '调整方向，让光束照向故障灯具。'),
    '古迹修复': ('沿古迹周围寻找散落的碎片。', '对照窗口缺口和碎片轮廓。', '把形状相符的碎片逐块放回。'),
}


@lru_cache(maxsize=16)
def load_picture(key: str, width: int, height: int, crop: tuple | None, radius: int = 0, dark: bool = False) -> Image.Image:
    path = BASE / 'atlas' / f'{key}.webp'
    if not path.exists():
        path = BASE / 'puzzles' / f'{key}.webp'
    with Image.open(path) as im:
        im = im.convert('RGBA')
        if crop:
            im = im.crop(crop)
        contained = ImageOps.contain(im, (width, height), Image.Resampling.LANCZOS)
        if radius > 0:
            border = (217, 194, 152, 42) if dark else (24, 24, 27, 28)
            return round_image(contained, radius, border=border)
        return contained


def picture(key: str, width: int, height: int, crop: tuple | None = None):
    return ImageTk.PhotoImage(load_picture(key, width, height, crop, 0, False))


class Atlas:
    def __init__(self, radar):
        self.r = radar
        self.target = self.reference = None
        self.entry = self.floor = ''
        self.entries = []
        self.pins = []
        self.expanded = False
        self.entry_photo = False
        self.zoom = False
        self.blocked = None
        self.guide = None
        self.viewed = False

    def nearby_puzzle(self):
        r = self.r
        if (not r.live or r.under or not r.fix or r.fix.score < .55 or r.plan.pinned
                or r.book.tab or self.target <= 0 or self.viewed):
            return None
        close = sorted((math.hypot(s.x - r.fix.x, s.y - r.fix.y), n) for n, s in r.plan.spots.items()
                       if s.category in ('解谜', '密码箱') and not s.underground
                       and n not in r.done and n not in r.plan.skipped)
        if not close or close[0][0] > min(12, r.boxes[0][0] - 3):
            return None
        if len(close) > 1 and close[1][0] - close[0][0] < 4:
            return None
        return close[0][1]

    def track(self):
        r = self.r
        target = r.boxes[0][1] if r.boxes else None
        if target != self.target:
            self.target = target
            self.guide = None
            self.viewed = False
            self.entry = ''
            self.entries = []
            self.floor = INFO.get(target, {}).get('floor', '')
            self.entry_photo = bool(self.floor)
            self.zoom = False
            self.blocked = None
            self.expanded = False
        if not target:
            return
        spot = r.plan.spots[target]
        if self.guide in r.done:
            self.guide = None
        if self.floor and not self.entry:
            self.entries = entry_options(r.fix, target, spot.x, spot.y)
            self.entry = self.entries[0]
        if r.panel or r.compact or target == self.blocked:
            return
        close = r.boxes[0][0] * .75 <= 18
        eligible = spot.category in ('解谜', '密码箱')
        nearby = r.plan.mechanisms.get(target)
        if not self.viewed and not self.floor and r.live and close and nearby and nearby not in r.done:
            self.guide = nearby
        elif target > 0 and not self.floor:
            self.guide = self.nearby_puzzle() if not self.viewed else self.guide
        if not self.floor and eligible:
            self.guide = target
        show_target = (target > 0 or eligible) and (not r.live or close or target == r.plan.pinned)
        if self.floor or (self.guide and target > 0) or show_target:
            self.expanded = True

    def toggle(self):
        self.expanded = not self.expanded
        self.blocked = None if self.expanded else self.target

    def show_floor(self):
        self.guide = None
        self.expanded = True
        self.blocked = None
        self.entry_photo = False
        self.zoom = False

    def draw(self):
        r = self.r
        p = r.pal
        n = self.guide or self.target
        info = INFO.get(n, {})
        name = r.plan.spots[n].name if n else '寻宝图册'
        if self.guide and self.guide != self.target:
            name = '附近 · ' + name
        r.label(290, 21, name[:13], 14, p['text'], bold=True)
        ident = info.get('id', '')
        if ident:
            r.ui.tile(510, 10, 62, 22, p['tile'], 11)
            r.label(541, 21, ident, 10.5, p['dim'], 'center', True)
        r.ui.button(581, 7, 28, 28, '×', self.toggle, 'circle', 16, radius=14)
        self.pins = []
        if self.target is None:
            r.label(446, 255, '先在左侧地图点选起点', 14, p['dim'], 'center')
            return
        if self.guide:
            self.puzzle(self.guide)
        elif self.floor:
            self.underground()
        else:
            self.surface()
        r.label(446, 571, 'Gucia Library  ·  Hyperlayer  /  非官方资料', 9.5, p['muted'], 'center')

    def show(self, key, center, size, crop=None, radius=14):
        r = self.r
        try:
            im = load_picture(key, *map(r.p, size), crop, r.p(radius) if radius else 0, r.pal['mode'] == 'dark')
            pic = r.assets.hold(ImageTk.PhotoImage(im))
            r.cv.create_image(*map(r.p, center), image=pic)
            return pic
        except OSError:
            r.label(*center, '图片未找到', 12, r.pal['dim'], 'center')
            return None

    def change_guide(self, n):
        self.viewed = True
        self.guide = n

    def puzzle(self, n):
        r = self.r
        p = r.pal
        s = r.plan.spots[n]
        info = INFO.get(n, {})
        if info.get('id') and (BASE / 'puzzles' / (info['id'] + '.webp')).exists():
            self.show(info['id'], (446, 145), (320, 188), radius=14)
        else:
            x, y = round(s.x * 2), round(s.y * 2)
            crop = r.streets.crop((x - 160, y - 94, x + 160, y + 94))
            framed = round_image(crop.resize((r.p(320), r.p(188)), Image.Resampling.LANCZOS),
                                 r.p(14), border=p['img_border'], scrim_bottom=r.p(36))
            self.map_photo = r.assets.hold(ImageTk.PhotoImage(framed))
            r.cv.create_image(r.p(446), r.p(145), image=self.map_photo)
            r.cv.create_oval(*map(r.p, (437, 136, 455, 154)), outline='#f3d89c', width=max(1, r.p(1.5)))
            r.cv.create_oval(*map(r.p, (440, 139, 452, 151)), fill='#f3d89c', outline='#111114', width=2)
            r.label(297, 224, '位置示意 · 暂无实景', 11, '#f3d89c', bold=True)
        gap = math.hypot(r.fix.x - s.x, r.fix.y - s.y)
        r.label(290, 260, r.areas[s.area] + '  ·  ' + distance(gap), 12, p['text'], bold=True)
        if self.floor or n != self.target:
            r.ui.button(484, 244, 120, 31, '返回楼层图' if self.floor else '查看宝箱',
                        partial(self.change_guide, None), 'link', 12, radius=10)
        r.ui.tile(287, 286, 318, 160, p['panel'], 16)
        steps = GUIDES.get(s.name)
        if s.code:
            steps = ('靠近锁箱，打开密码输入界面。', '按上面的顺序输入四位数字。', '确认后检查箱子是否打开。')
        r.label(302, 310, '密码  ' + s.code if s.code else '操作步骤', 14, p['gold'] if s.code else p['text'], bold=True)
        for i, line in enumerate(steps):
            y = 345 + i * 35
            r.ui.tile(300, y - 10, 20, 20, p['tile'], 7)
            r.label(310, y, str(i + 1), 10.5, p['text'], 'center', True)
            r.label(328, y, line, 12, p['dim'])
        box = r.plan.rewards.get(n)
        jump = (not r.live or r.pad.chests) and box and box not in r.done and box not in r.inferred and box not in r.plan.skipped
        hint = info.get('hint') or '确认完成后才会从雷达隐藏'
        action = '标记已开启' if s.code else '标记机关完成'
        if jump:
            hint = '推荐附近精工箱 ' + INFO[box]['id'] + '，开箱另记'
            action = '机关完成，去找宝箱  ›'
        elif box in r.done:
            hint = '附近精工箱已有记录，可在设置里找回'
        r.label(446, 467, hint[:26], 11, p['dim'], 'center')
        r.ui.button(287, 489, 318, 44, action, partial(r.confirm, n), 'primary', 13, radius=22)

    def surface(self):
        r = self.r
        p = r.pal
        info = INFO.get(self.target, {})
        if self.target > 0 or (info.get('id') and (BASE / 'puzzles' / (info['id'] + '.webp')).exists()):
            self.show(info['id'], (446, 145), (320, 188), radius=14)
        else:
            r.ui.tile(287, 56, 318, 178, p['panel'], 16)
            spot = r.plan.spots[self.target]
            r.label(446, 118, spot.name[:16], 16, p['text'], 'center', True)
            r.label(446, 154, spot.tip or '按左侧地图的金色标记前往', 12, p['dim'], 'center')
            if spot.code:
                r.label(446, 192, '密码   ' + spot.code, 19, p['gold'], 'center', True)
        r.label(288, 255, r.areas[r.boxes[0][5]] + '   ·   ' + distance(r.boxes[0][0]), 12.5, p['text'], bold=True)
        if 'z' in info:
            ref = self.reference == self.target
            r.ui.button(488, 240, 116, 29, '当前高度参照' if ref else '设为高度参照',
                        partial(setattr, self, 'reference', self.target), 'on' if ref else '', 11, radius=14)
        grid = r.plan.mechanisms.get(self.target)
        if grid:
            name = '电网' if grid in r.plan.grids else '极锥'
            if grid in r.done:
                r.label(288, 294, '附近' + name + '  ' + INFO[grid]['id'], 12, p['text'])
                status = '电网已关' if name == '电网' else '极锥已重启'
                r.label(603, 294, status + ' · 宝箱待开', 11.5, p['mint'], 'e', True)
            else:
                r.ui.button(288, 277, 166, 34, name + '解法  ' + INFO[grid]['id'], partial(self.change_guide, grid), 'link', 12, radius=10)
                label = '标记电网已关' if name == '电网' else '标记极锥重启'
                r.ui.button(466, 277, 138, 34, label, partial(r.confirm, grid), 'on', 12, radius=17)
        else:
            hint = info.get('hint') or '点下方任意一行，可切换首个目标。'
            for i, line in enumerate(wrap(hint, width=25)[:2]):
                r.label(288, 281 + i * 19, line, 11.5, p['dim'])
        r.ui.tile(287, 320, 318, 226, p['panel'], 16)
        r.label(302, 342, '接下来的路线', 13, p['text'], bold=True)
        r.label(592, 342, '与上一站的高差', 10.5, p['muted'], 'e')
        r.ui.divider(298, 356, 296)
        prev = self.reference
        for i, (_, num, *_) in enumerate(r.boxes[:6]):
            content = INFO.get(num, {})
            label = relative(prev, num) if prev else ''
            if i == 0 and prev is not None and label:
                label = '较' + INFO[prev]['id'] + ' ' + label
            elif i == 0 and 'z' in content:
                label = '起点' if prev != num else '当前参照'
            ry = 374 + 29 * i
            if i == 0:
                r.ui.tile(293, ry - 12, 306, 25, p['tile'], 9)
            r.label(303, ry, f'{i + 1}', 11.5, p['gold'] if i == 0 else p['muted'], bold=True)
            r.label(322, ry, r.plan.spots[num].name[:10], 12, p['text'], bold=i == 0)
            r.label(590, ry, (label or distance(r.boxes[i][0])) + '   ›', 11, p['gold'] if i == 0 else p['dim'], 'e')
            r.ui.area(289, 360 + 29 * i, 314, 28, partial(r.choose, num), radius=9)
            prev = num

    def underground(self):
        r = self.r
        p = r.pal
        f = FLOORS[self.floor]
        goal = FLOORS[INFO[self.target]['floor']]
        r.label(288, 62, f['name'] + ' · ' + goal['label'], 12.5, p['text'], bold=True)
        spot = r.plan.spots[self.target]
        label = '看宝箱' if self.target > 0 else '看目标'
        r.ui.button(520, 47, 84, 30, label if self.entry_photo else '看入口',
                    partial(setattr, self, 'entry_photo', not self.entry_photo), 'on', 12, radius=15)
        key = self.entry if self.entry_photo else INFO[self.target]['id']
        if self.entry_photo or self.target > 0 or (BASE / 'puzzles' / (key + '.webp')).exists():
            self.show(key, (446, 164), (304, 172), radius=14)
        else:
            r.ui.tile(294, 78, 304, 172, p['panel'], 14)
            r.label(446, 164, '此点暂无实景，见下方楼层图', 12, p['dim'], 'center')
        d, _, _ = offset(r.fix, self.entry)
        r.label(288, 271, f'入口 {self.entry}  ·  {distance(d)}', 12, p['text'], bold=True)
        if not self.zoom:
            if spot.category in ('解谜', '密码箱'):
                r.ui.button(425, 256, 90, 30, '图解步骤', partial(self.change_guide, self.target), 'link', 12, radius=10)
            r.ui.area(293, 79, 306, 171, partial(setattr, self, 'entry_photo', not self.entry_photo), radius=14)
            if len(self.entries) > 1:
                r.ui.button(519, 256, 85, 30, '换入口 ›', partial(self.press, 555, 270), 'on', 12, radius=15)
        note = INFO[self.target].get('hint', '') if not self.entry_photo else ''
        r.label(288, 295, note[:27] or '入口按平面距离推荐，通路请对照楼层图', 10.5, p['dim'])
        if self.zoom:
            r.rect(278, 44, 338, 274, p['side'])
        self.draw_floor(f)
        r.ui.area(287, 80 if self.zoom else 307, 318, 431 if self.zoom else 205, self.press, 'crosshair', radius=14)
        multi = sum(v['scene'] == f['scene'] for v in FLOORS.values()) > 1
        if multi:
            r.ui.button(288, 518, 82, 26, '‹ 上一层', partial(self.press, 302, 530), size=11, radius=13)
            r.ui.button(522, 518, 82, 26, '下一层 ›', partial(self.press, 566, 530), size=11, radius=13)
            r.ui.area(380, 518, 132, 26, partial(self.press, 446, 530), radius=10)
        r.label(446, 532, f['label'] + ('  ·  目标层' if f == goal else ''), 12, p['gold'], 'center', True)

    def draw_floor(self, f):
        r = self.r
        p = r.pal
        # 楼层线稿为浅灰，视口保持沉稳暗底以获得清晰可读性
        if self.zoom:
            r.ui.tile(285, 52, 322, 456, p['floor_bg'], 14, outline=p['border_hi'])
        else:
            r.ui.tile(285, 307, 322, 204, p['floor_bg'], 14, outline=p['border_hi'])
        x, y, w, h = f['box']
        crop = (x, y, x + w, y + h)
        cx, cy = 446, (280 if self.zoom else 415)
        if self.zoom:
            target = INFO[self.target]
            tx, ty = target['xy'] if target['floor'] == self.floor else (x + w / 2, y + h / 2)
            size = min(w, h, 780)
            x, y = round(tx - size / 2), round(ty - size / 2)
            w = h = size
            crop = (x, y, x + w, y + h)
        pic = self.show(self.floor, (cx, cy), (314, 436 if self.zoom else 190), crop, radius=0)
        if not pic:
            return
        dots = [(n, v) for n, v in INFO.items() if v.get('floor') == self.floor and n not in r.done]
        for num, inf in sorted(dots, key=lambda item: item[0] == self.target):
            u, v = inf['xy']
            if not (x <= u <= x + w and y <= v <= y + h):
                continue
            a = cx + ((u - x) / w - .5) * pic.width() / r.scale
            b = cy + ((v - y) / h - .5) * pic.height() / r.scale
            selected = num == self.target
            color = '#f0cc7c' if selected else '#f4f4f5' if num > 0 else '#a78bfa'
            self.pins.append((a, b, num))
            radius = 5.5 if selected else 3.2
            if selected:
                r.cv.create_oval(*map(r.p, (a - 11, b - 11, a + 11, b + 11)), outline='#f0cc7c', width=max(1, r.p(1.8)))
            r.cv.create_oval(*map(r.p, (a - radius, b - radius, a + radius, b + radius)), fill=color, outline='#111114', width=max(1, r.p(1)))
        r.label(297, 321 if not self.zoom else 67, '点图还原' if self.zoom else '点图放大', 10, '#e4e4e7', bold=True)
        r.label(446, 553, '金色目标  ·  银白宝箱  ·  紫色其他点位', 9.5, p['muted'], 'center')

    def press(self, x: float, y: float):
        r = self.r
        if y < 42:
            if x >= 578:
                self.toggle()
            return
        if not self.target:
            return
        if not self.floor:
            if x > 490 and 232 < y < 269 and 'z' in INFO.get(self.target, {}):
                self.reference = self.target
            elif 359 <= y < 533:
                index = int((y - 359) // 29)
                if index < len(r.boxes):
                    r.choose(r.boxes[index][1])
            return
        if y >= 515:
            levels = [k for k, v in FLOORS.items() if v['scene'] == FLOORS[self.floor]['scene']]
            delta = -1 if x < 383 else 1 if x > 509 else 0
            self.floor = levels[(levels.index(self.floor) + delta) % len(levels)] if delta else INFO[self.target]['floor']
            self.zoom = False
        elif self.zoom or y >= 307:
            d, n = min(((math.hypot(x - u, y - v), n) for u, v, n in self.pins), default=(100, 0))
            if d < 7 and n != self.target:
                r.choose(n)
            else:
                self.zoom = not self.zoom
        elif y < 252:
            self.entry_photo = not self.entry_photo
        elif y < 290 and x > 501:
            self.entry = self.entries[(self.entries.index(self.entry) + 1) % len(self.entries)]
            self.entry_photo = True
