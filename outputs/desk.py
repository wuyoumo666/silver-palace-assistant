"""悬浮栏、地图和设置共用的点击区域与操作。"""
from functools import partial
from PIL import Image, ImageTk, ImageOps
from atlas_data import INFO
from explore import CHESTS, MATERIALS
from navigation import distance
from quests import QUESTS, KINDS
from gamepad import ACTIONS, DEFAULT, MODES, describe, key_name
from guide import Island, compose
from theme import (
    BG, SIDE, PANEL, PANEL_HI, TILE, TILE_HI, SLOT,
    ACTIVE, ACTIVE_EDGE, GOLD_BG, GOLD_EDGE, WARN_BG, WARN_FG, WARN_EDGE,
    BORDER, BORDER_HI, EDGE, TEXT, DIM, MUTED, MINT, MINT_HI, GOLD, GOLD_HI, INK,
    make_surface, render_surface, round_image,
)

GROUPS = {
    '宝箱与解谜': (*CHESTS, '节庆箱', '保险箱', '解谜', '密码箱'),
    '采集材料': MATERIALS,
    '街区任务': KINDS,
    '街头收集': ('包裹', '邮筒', '藏品', '木箱', '食物'),
    '战斗挑战': ('强敌', '清剿', '委托', '危机', '噩梦', '悬赏'),
    '城市探索': ('纵向水道', '重启水道', '环流水道', '思维图钉', '地标'),
}

# 按钮视觉样式表（柔雾低对比丝绒体系）：(top_fill, bot_fill, fg, outline_top, outline_bot, glint, bold, depth_lip)
_STYLES = {
    'primary': ('#e5d8c0', '#d3c1a2', INK, '#efe6d5', '#b5a282', (255, 255, 255, 85), True, 0),
    'gold':    ('#e8dcc6', '#d6c4a4', INK, '#f0e7d6', '#b8a586', (255, 255, 255, 85), True, 0),
    'on':      ('#322e27', '#292620', GOLD_HI, '#685c49', '#3e372d', (255, 246, 228, 32), True, 0),
    'quiet':   (None, None, DIM, None, None, None, False, 0),
    'link':    (None, None, GOLD, None, None, None, True, 0),
    'off':     (PANEL, '#1b1c22', MUTED, EDGE, '#22242c', None, False, 0),
    'warn':    ('#362527', '#2d1f21', WARN_FG, '#644246', '#402b2e', (255, 220, 215, 28), True, 0),
    '':        ('#282931', '#23242c', TEXT, '#373944', '#292b34', (255, 252, 246, 20), False, 0),
}


class Desk:
    WIDTH, BAR, OPEN = 384, 64, 378
    KEY = '#010203'

    def __init__(self, r):
        self.r = r
        self.page = '首页'
        self.expanded = self.inspecting = False
        self.record_previous = '更多'
        self.mode = '找宝箱'
        self.previous = ''
        self.group = '采集材料'
        self.draft = set()
        self.hits = []
        self.hover = None
        self.map_image = None
        self.record_page = 0
        self.record_kind = '自动'
        self.pad_previous = '首页'
        self.hud_preview = None
        self.input_tab = '手柄'
        self.selection = None
        self._radii: dict[tuple, int] = {}

    def area(self, x, y, w, h, fn, cursor='hand2', radius=8):
        self.hits.append((x, y, w, h, fn, cursor))
        self._radii[(x, y, w, h)] = radius

    def hit(self, x, y):
        return next((box for box in reversed(self.hits)
                     if box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]), None)

    def _draw_ring(self, box, fill_rgba, outline_rgba, tag, stroke=1):
        r = self.r
        x, y, w, h = box[:4]
        rad = self._radii.get((x, y, w, h), 8)
        pw, ph = max(2, r.p(w)), max(2, r.p(h))
        ob = (outline_rgba[0], outline_rgba[1], outline_rgba[2], max(32, outline_rgba[3] // 3))
        img = r.assets.surface(pw, ph, r.p(rad), fill_rgba, outline_rgba,
                               glint=(255, 250, 240, 38), stroke=max(1, r.p(stroke)), outline_bottom=ob)
        r.assets.hold(img)
        r.cv.create_image(r.p(x), r.p(y), image=img, anchor='nw', tags=tag)
        r.motion.ring(tag,box)

    def point(self, event=None):
        r = self.r
        box = self.hit(*r.motion.local(event.x,event.y)) if event else None
        if self.hover == box:
            return
        r.cv.delete('over')
        self.hover = box
        r.cv.configure(cursor=box[5] if box else '')
        if box and box[5] == 'hand2':
            self._draw_ring(box, (240, 232, 218, 12), (217, 194, 152, 125), 'over', 1.1)

    def choices(self):
        return sorted((b for b in self.hits if b[5] == 'hand2'), key=lambda b: (b[1] + b[3] / 2, b[0]))

    def select_first(self):
        options = self.choices()
        if self.floating and self.expanded:
            self.selection = (284, 83, 84, 36)
        else:
            self.selection = options[0][:4] if options else None
        self.highlight()

    def highlight(self):
        r = self.r
        r.cv.delete('selection')
        if not self.selection:
            return
        self._draw_ring(self.selection, (244, 199, 107, 18), (244, 199, 107, 235), 'selection', 1.8)

    def navigate(self, key: str):
        r = self.r
        if key == 'back':
            r.escape(None)
            return
        options = self.choices()
        if not options:
            return
        box = next((b for b in options if b[:4] == self.selection), None)
        if not box:
            self.select_first()
            return
        if key == 'ok':
            self.activate(box)
            return
        if key in ('prev', 'next'):
            step = 1 if key == 'next' else -1
            box = options[(options.index(box) + step) % len(options)]
        else:
            x, y, w, h = box[:4]
            dx, dy = {'←': (-1, 0), '→': (1, 0), '↑': (0, -1), '↓': (0, 1)}[key]

            def score(b):
                a, c, u, v = b[:4]
                i, j = a - x + (u - w) / 2, c - y + (v - h) / 2
                forward = i * dx + j * dy
                if forward < (u + w if dx else v + h) / 2 - 2:
                    return float('inf')
                offset = abs(j if dx else i)
                gap = max(0, offset - (v + h if dx else u + w) / 2)
                return forward + .36 * offset + 3 * gap

            candidate = min(options, key=score)
            if score(candidate) == float('inf'):
                return
            box = candidate
        self.selection = box[:4]
        self.point()
        self.highlight()

    def activate(self, box):
        r = self.r
        page = self.page, self.expanded, self.inspecting
        box[4]()
        if r.closing:
            return
        r.render(navigate=True)
        if page != (self.page, self.expanded, self.inspecting) or not any(b[:4] == self.selection for b in self.hits):
            self.select_first()
        else:
            self.highlight()

    def tile(self, x, y, w, h, color, radius=8, outline=None, bottom=None, glint=None, tags='',
             outline_bottom=None, glow=None, depth_lip=0):
        r = self.r
        if outline is None and color in (PANEL, PANEL_HI, TILE, ACTIVE, GOLD_BG, SLOT):
            outline, outline_bottom = {
                ACTIVE: ('#625746', '#3d362c'),
                GOLD_BG: ('#625746', '#3a3329'),
                SLOT: ('#1e2027', '#2b2d36'),
            }.get(color, ('#30323c', '#252730'))
        elif outline and outline_bottom is None and color in (PANEL, PANEL_HI, TILE):
            outline_bottom = '#252730'
        if bottom is None and color == PANEL:
            bottom = '#1c1d23'
        img = r.assets.surface(
            r.p(w), r.p(h), r.p(radius), color, outline, bottom, glint,
            stroke=1, outline_bottom=outline_bottom, glow=glow, depth_lip=depth_lip,
        )
        r.assets.hold(img)
        r.cv.create_image(r.p(x), r.p(y), image=img, anchor='nw', tags=tags)

    def button(self, x, y, w, h, label, fn, style='', size=12, radius=8, icon: str | None = None, tab=False):
        r = self.r
        top, bot, fg, out_t, out_b, glint, is_bold, lip = _STYLES.get(style, _STYLES[''])
        if top:
            self.tile(x, y, w, h, top, radius, outline=out_t, bottom=bot, glint=glint,
                      outline_bottom=out_b, depth_lip=lip, tags='thumb' if tab else '')
            if tab:
                r.cv.tag_raise('thumb','track')
        cy = y + (h - lip) / 2
        if icon:
            glyph = r.assets.glyph(icon, r.p(16), GOLD if style in ('', 'on') else fg)
            r.assets.hold(glyph)
            if w >= 200:
                ix = x + w / 2 - len(label) * size * 0.5 - 8
                r.cv.create_image(r.p(ix), r.p(cy), image=glyph)
                r.label(ix + 15, cy, label, size, fg, 'w', is_bold)
            else:
                r.cv.create_image(r.p(x + 24), r.p(cy), image=glyph)
                r.label(x + 41, cy, label, size, fg, 'w', is_bold)
        else:
            r.label(x + w / 2, cy, label, size, fg, 'center', is_bold)
        if fn:
            self.area(x, y, w, h, fn, radius=radius)

    def header_bg(self, x: int, y: int, w: int, h: int):
        r = self.r
        img = r.assets.header_bar(r.p(w), r.p(h))
        r.assets.hold(img)
        r.cv.create_image(r.p(x), r.p(y), image=img, anchor='nw')

    def divider(self, x: int, y: int, w: int, diamond: bool = True):
        r = self.r
        img = r.assets.divider(r.p(w), r.p(9), diamond)
        r.assets.hold(img)
        r.cv.create_image(r.p(x), r.p(y - 4), image=img, anchor='nw')

    def frame_chrome(self, w: int, h: int, split_x: int | None = None):
        """为大窗口绘制 1px 精致液银外边框与可选中缝线。"""
        r = self.r
        r.cv.create_rectangle(0, 0, r.p(w) - 1, r.p(h) - 1, outline=BORDER_HI, width=1)
        if split_x:
            r.rect(split_x, 0, 1, h, EDGE)

    def heading(self, text, back):
        r = self.r
        self.header_bg(0, 0, 618, 59)
        self.button(16, 12, 82, 35, '‹  返回', back, radius=9)
        r.label(309, 29.5, text, 16.5, TEXT, 'center', True)
        if r.live and self.page != '更多':
            self.button(504, 12, 98, 35, '停用实时', self.stop, 'warn', radius=9)
        elif self.page not in ('更多', '记录', '筛选', '手柄'):
            self.button(526, 12, 76, 35, '更多设置', self.settings, 'quiet', radius=9)

    @property
    def floating(self) -> bool:
        r = self.r
        if r.play.hwnd:
            return False
        if self.page:
            return self.page == '首页'
        return r.live and not self.inspecting and (r.play.target is not None or
                r.status in ('等待游戏', '已暂停', '截取失败', '手动地图'))

    def fold(self):
        self.expanded = not self.expanded
        if self.expanded:
            self.r.play.poll_start()
        self.r.slide()

    def return_bar(self):
        self.inspecting = False
        self.r.compact = False
        self.page = '' if self.r.live else '首页'

    def inspect(self):
        r = self.r
        if not r.live:
            self.start(self.mode)
            return
        self.inspecting = True
        self.page = ''

    def draw_shell(self, pixel_h: int):
        """绘制或刷新柔雾烟熏悬浮栏外壳，展开动画全程无平口。"""
        r = self.r
        pw = r.p(self.WIDTH)
        ph = max(r.p(self.BAR), pixel_h)
        rad = r.p(20 if ph > r.p(self.BAR + 20) else 22)
        out_t = '#84745a' if r.live else '#494b56'
        out_b = '#463e32' if r.live else '#2b2d36'
        if r.slide_job is not None:
            im = make_surface(pw, ph, rad, '#212229', out_t, '#17181d', (255, 250, 240, 34), 1, oversample=1)
        else:
            im = render_surface(
                pw, ph, rad, '#212229', out_t, '#17181d', (255, 250, 240, 40), 1,
                outline_bottom=out_b, glow=(224, 206, 174, 28 if r.live else 20),
            ).copy()
        # 透明色键窗口（-transparentcolor）不支持半透明外沿，硬切外缘 Alpha 避免黑毛边
        im.putalpha(im.getchannel('A').point(lambda a: 255 if a >= 120 else 0))
        photo = ImageTk.PhotoImage(im)
        r._slide_shell = photo
        items = r.cv.find_withtag('shell')
        if items:
            r.cv.itemconfigure(items[0], image=photo)
        else:
            r.cv.create_image(0, 0, image=photo, anchor='nw', tags='shell')
            r.cv.tag_lower('shell')

    def home(self):
        r = self.r
        open_body = self.expanded or r.slide_job is not None
        h_px = r.slide_height if r.slide_job is not None else r.p(self.OPEN if open_body else self.BAR)
        self.draw_shell(h_px)

        # 4x 抗锯齿星盘罗盘徽标
        emblem = r.assets.emblem(r.p(38), active=r.live)
        r.assets.hold(emblem)
        r.cv.create_image(r.p(14), r.p(13), image=emblem, anchor='nw')

        title = '寻宝雷达'
        sub = '未开启 · 不读屏'
        dot_col = MUTED
        if r.live:
            title, sub, dot_col = '等待游戏', '切回游戏自动定位', GOLD
            if r.fix:
                title, sub, dot_col = '识别已暂停', '切回游戏继续', MINT
            if r.status == '截取失败':
                title, sub, dot_col = '定位失败', '请检查游戏窗口', WARN_FG
        if r.play.target:
            title, sub, dot_col = '快捷菜单', '识别已暂停', MINT
            if r.reward_active() and r.notice.startswith('请'):
                sub, dot_col = r.notice, GOLD
        r.label(62, 22, title, 14.5, TEXT, bold=True)
        # 状态微圆点 + 副标题
        r.cv.create_oval(*map(r.p, (63, 40.5, 68, 45.5)), fill=dot_col, outline='')
        r.label(73, 43, sub, 10.5, MINT if (r.live and r.fix) else GOLD if r.live else DIM)

        if r.play.target:
            self.button(152, 12, 86, 40, '返回游戏', r.play.resume, 'primary', 13, radius=11)
            self.button(240, 12, 76, 40, '停止识别', self.stop, 'quiet', 12, radius=11)
        else:
            self.button(161, 12, 92, 40, '停止识别' if r.live else '开启识别',
                        self.toggle_live, 'warn' if r.live else 'primary', 13.5, radius=11)
            self.button(260, 12, 57, 40, '收起' if self.expanded else '展开', self.fold, '', 12.5, radius=11)
        self.button(318, 13, 30, 38, '−', r.minimize, 'quiet', 17, radius=9)
        self.button(348, 13, 31, 38, '×', r.request_close, 'quiet', 18, radius=10)

        if not open_body:
            return
        self.divider(18, 66, 348, diamond=True)
        self.shortcuts()
        self.button(16, 188, 171, 42, '查看定位' if r.live else '离线地图', self.inspect, radius=10, icon='map')
        self.button(197, 188, 171, 42, '任务攻略', self.tasks, radius=10, icon='book')
        self.button(16, 238, 171, 42, '快捷键与悬浮', self.controller, radius=10, icon='pad')
        self.button(197, 238, 171, 42, '更多设置', self.settings, radius=10, icon='gear')
        self.divider(18, 289, 348, diamond=False)
        tip = '方向键选择  ·  A / Enter 确认  ·  B / Esc 返回' if r.play.target else f'已记录  {len(r.done)}'
        r.label(18, 307, tip, 10.5 if r.play.target else 11.5, DIM)
        self.button(242, 292, 126, 30, '记录与恢复  ›', partial(self.records, '自动'), 'link', 12, radius=8)
        for i, (option, title) in enumerate((('chests', '宝箱探查'), ('region', '当前区域'))):
            enabled = getattr(r.pad, option)
            x = 16 + 181 * i
            self.button(x, 328, 171, 35, '', partial(r.toggle_option, option), 'on' if enabled else '', radius=9)
            r.label(x + 13, 345, title, 12, TEXT, bold=True)
            r.label(x + 112, 345, '开' if enabled else '关', 11, GOLD if enabled else DIM, 'e')
            self.tile(x + 121, 336, 36, 19, GOLD if enabled else EDGE, 9)
            a = x + (140 if enabled else 124)
            r.cv.create_oval(*map(r.p, (a, 339, a + 13, 352)), fill=INK if enabled else DIM, outline='')

    def shortcuts(self):
        r = self.r
        count = len(r.plan.selected)
        title = '基础、精工、珍藏宝箱' if r.plan.selected == set(CHESTS) else f'已选择 {count} 类点位'
        r.label(20, 88, '指引目标', 10.5, MUTED)
        r.label(20, 111, title, 14, TEXT, bold=True)
        self.button(284, 83, 84, 36, '筛选', self.filters, 'on', 12.5, radius=10)
        self.tile(16, 137, 352, 39, PANEL, 11, outline=BORDER)
        pad = r.pad
        configured = [key_name(table['menu']) for table in pad.bindings.values() if pad.desktop and table['menu']]
        if pad.enabled and pad.keys['menu']:
            configured.append(describe(pad.keys['menu']))
        if configured:
            hint = ' / '.join(configured)
            if len(hint) > 29:
                hint = configured[0] + ' 等'
            label = '菜单 / 回游戏'
        elif pad.keys['map'] and pad.enabled:
            hint, label = describe(pad.keys['map']), '游戏内展开地图'
        else:
            hint, label = '点此设置  ›', '菜单 / 回游戏'
        r.label(29, 156.5, label, 12, DIM)
        r.label(353, 156.5, hint, 12, GOLD, 'e', True)
        self.area(16, 137, 352, 39, self.controller, radius=11)

    def start(self, mode):
        r = self.r
        self.mode = mode
        self.page = ''
        self.inspecting = True
        r.book.close()
        r.book.area = r.book.goal = None
        r.book.filter = 0
        r.atlas.blocked = None
        r.plan.pinned = None
        r.plan.route.clear()
        r.plan.skipped.clear()
        r.under = False
        r.entry_fix = None
        if r.live:
            r.observer.pending = None
        r.overview = False

    def chests(self):
        self.start('找宝箱')
        self.r.plan.selected = set(CHESTS)

    def tasks(self):
        self.start('做任务')
        self.r.book.open()

    def back(self):
        r = self.r
        if self.page == '手柄':
            if r.pad.edit or r.pad.listening:
                r.pad.record(None)
            else:
                self.page = self.pad_previous
                r.pad.reset()
        elif self.page == '记录':
            self.page = self.record_previous
        elif self.page in ('更多', '筛选'):
            self.page = self.previous
        elif self.floating:
            if r.play.target:
                r.play.resume()
            elif self.expanded:
                self.fold()
            else:
                r.request_close()
        else:
            self.return_bar()

    def settings(self):
        self.previous, self.page = self.page, '更多'

    def filters(self):
        self.previous, self.page = self.page, '筛选'
        self.draft = self.r.plan.selected.copy()
        self.group = next((k for k, v in GROUPS.items() if self.draft.intersection(v)), next(iter(GROUPS)))

    def apply(self):
        if not self.draft:
            return
        bar = self.previous == '首页' or (self.r.live and not self.inspecting)
        self.start('做任务' if self.draft <= set(KINDS) else
                   '找宝箱' if self.draft <= set(CHESTS) else '探索')
        self.r.plan.selected = self.draft.copy()
        if bar:
            self.return_bar()

    def options(self):
        r = self.r
        self.heading('选择点位', self.back)
        r.label(24, 92, '要指引哪些目标？', 17.5, TEXT, bold=True)
        self.button(422, 76, 84, 32, '全部选中', partial(self.draft.update, r.plan.categories), 'quiet', 12)
        self.button(511, 76, 84, 32, '全部清空', self.draft.clear, 'quiet', 12)
        for i, (group, items) in enumerate(GROUPS.items()):
            y = 132 + 55 * i
            active = group == self.group
            self.tile(24, y, 159, 48, ACTIVE if active else PANEL, 10,
                      outline=ACTIVE_EDGE if active else BORDER,
                      glint=(255, 246, 228, 24) if active else None)
            if active:
                r.rect(25, y + 14, 2, 20, GOLD)
            r.label(40, y + 24, group, 13, GOLD_HI if active else TEXT, bold=active)
            count = len(self.draft.intersection(items))
            if count:
                self.tile(146, y + 13, 26, 22, '#3c352b' if active else TILE, 7, outline=ACTIVE_EDGE if active else BORDER)
                r.label(159, y + 24, str(count), 11, GOLD_HI if active else GOLD, 'center', True)
            self.area(24, y, 159, 48, partial(setattr, self, 'group', group), radius=10)
        items = GROUPS[self.group]
        self.tile(198, 132, 396, 323, PANEL, 12, outline=BORDER)
        r.label(218, 165, self.group, 15.5, TEXT, bold=True)
        self.button(476, 147, 106, 35, '只选这组', partial(setattr, self, 'draft', set(items)), 'link', 12.5)
        for i, k in enumerate(items):
            selected = k in self.draft
            x, y = 218 + i % 2 * 183, 199 + i // 2 * 57
            self.button(x, y, 172, 46, k,
                        partial(self.draft.symmetric_difference_update, {k}), 'on' if selected else '', 12.5, radius=10)
            if selected:
                r.cv.create_oval(*map(r.p, (x + 15, y + 19.5, x + 22, y + 26.5)), fill=GOLD, outline='')
        r.label(25, 480, '不同组可以一起选，切换分组会自动保留已选项。', 11.5, DIM)
        r.rect(24, 504, 570, 1, EDGE)
        r.label(25, 542, f'已选 {len(self.draft)} 类' if self.draft else '请至少选一类点位', 14, GOLD_HI if self.draft else DIM, bold=True)
        self.button(402, 519, 192, 46, '应用筛选', self.apply if self.draft else None,
                    'primary' if self.draft else 'off', 14, radius=11)
        self.frame_chrome(618, 588)

    def stop(self):
        self.r.pad.record(None)
        self.r.manual(None)
        self.return_bar()
        self.expanded = False

    def toggle_live(self):
        if self.r.live:
            self.stop()
            return
        self.r.live_toggle()

    def preference(self, x, y, title, owner, attr, yes='开启', no='关闭'):
        r = self.r
        val = getattr(owner, attr)
        r.label(x, y, title, 13, TEXT)
        # 现代分段胶囊凹槽
        self.tile(381, y - 19, 191, 38, SLOT, 10, outline=EDGE)
        self.button(385, y - 16, 88, 32, no, partial(setattr, owner, attr, False),
                    'on' if not val else 'quiet', 12, radius=8)
        self.button(480, y - 16, 88, 32, yes, partial(setattr, owner, attr, True),
                    'on' if val else 'quiet', 12, radius=8)

    def more(self):
        r = self.r
        self.heading('更多设置', self.back)
        self.button(287, 75, 140, 34, '快捷键与悬浮  ›', self.controller, 'on', 12.5, radius=9)
        r.label(27, 93, '地图与路线', 14.5, TEXT, bold=True)
        self.button(449, 75, 144, 34, '记录与恢复  ›', partial(self.records, '自动'), 'link', 12.5, radius=9)
        self.tile(24, 116, 570, 195, PANEL, 12, outline=BORDER)
        self.preference(43, 144, '目标排序', r.plan, 'enabled', '规划路线', '距离最近')
        r.rect(43, 167, 529, 1, EDGE)
        self.preference(43, 190, '优先找珍藏宝箱', r.plan, 'prefer')
        r.rect(43, 213, 529, 1, EDGE)
        self.preference(43, 236, f'隐藏疑似已开（{len(r.inferred)}）', r, 'filtering')
        if r.inferred:
            n = r.inferred[-1]
            self.button(221, 220, 139, 32, '找回 ' + INFO.get(n, {}).get('id', str(n)),
                        partial(r.restore_chest, n), 'link', 12)
        r.rect(43, 259, 529, 1, EDGE)
        self.preference(43, 282, '实时模式下显示常驻指引', r, 'hud')

        r.label(27, 344, '进度备份', 14.5, TEXT, bold=True)
        self.tile(24, 366, 570, 70, PANEL, 12, outline=BORDER)
        r.label(43, 391, 'Gucia 地图进度', 13, TEXT, bold=True)
        r.label(43, 413, '导入时自动保留本机已有记录', 11, DIM)
        self.button(358, 382, 100, 38, '导入进度', partial(r.transfer, True), radius=9)
        self.button(466, 382, 103, 38, '导出进度', partial(r.transfer, False), radius=9)

        r.label(27, 467, '实时识图', 14.5, TEXT, bold=True)
        self.tile(24, 490, 570, 74, PANEL, 12, outline=GOLD_EDGE if not r.live else WARN_EDGE,
                  outline_bottom='#4d3c1f' if not r.live else '#4a2228')
        w_icon = r.assets.glyph('warn', r.p(20), GOLD)
        r.assets.hold(w_icon)
        r.cv.create_image(r.p(49), r.p(527), image=w_icon)
        r.label(69, 515, '实时模式会读取游戏画面，存在封号风险。', 12, GOLD, bold=True)
        r.label(69, 539, '默认关闭。手动地图与任务攻略可离线独立使用。', 11, DIM)
        self.button(443, 507, 126, 40, '停用实时' if r.live else '开启实时…', self.toggle_live, 'warn', 12.5, radius=10)
        self.frame_chrome(618, 588)

    def controller(self):
        self.pad_previous, self.page = self.page, '手柄'
        self.r.pad.record(None)
        self.r.play.poll_start()

    def pad_option(self, key, value):
        pad = self.r.pad
        pad.record(None)
        setattr(pad, key, value)
        pad.save()
        self.r.play.mode = pad.mode

    def controls_page(self):
        r = self.r
        pad = r.pad
        self.heading('快捷键与悬浮', self.back)
        r.label(25, 86, '游戏内显示', 14, TEXT, bold=True)
        # 顶部分段模式槽
        self.tile(249, 67, 349, 38, SLOT, 10, outline=EDGE)
        for i, mode in enumerate(MODES):
            title = '灵动岛' if mode == '精简' else mode
            self.button(253 + 115 * i, 70, 110, 32, title, partial(self.pad_option, 'mode', mode),
                        'on' if pad.mode == mode else 'quiet', 12, radius=8)
        if self.hud_preview is None or self.hud_preview.width() != r.p(570):
            pic = ImageOps.fit(r.streets.crop((2650, 1100, 4190, 1380)), (r.p(570), r.p(65)), Image.Resampling.LANCZOS)
            self.hud_preview = ImageTk.PhotoImage(round_image(pic, r.p(11), border=(255, 255, 255, 42)))
        r.cv.create_image(r.p(24), r.p(114), image=self.hud_preview, anchor='nw')
        plain = pad.mode == '仅箭头'
        head = Island(r.scale).header('' if plain else '精工宝箱   约36米', 20, -36)
        self.island_preview = ImageTk.PhotoImage(compose(head, None, 0.0, plain))
        r.cv.create_image(r.p(309), r.p(146), image=self.island_preview)
        if pad.mode == '完整面板':
            self.tile(472, 121, 112, 51, PANEL, 9, outline=ACTIVE_EDGE)
            r.label(528, 137, '寻宝雷达', 11, TEXT, 'center', True)
            r.label(528, 157, '右侧常驻', 10.5, MINT, 'center')

        controller = self.input_tab == '手柄'
        self.tile(21, 190, 158, 38, SLOT, 10, outline=EDGE, tags='track')
        for i, tab in enumerate(('手柄', '键鼠')):
            self.button(24 + 78 * i, 193, 74, 32, tab, partial(self.switch_input, tab),
                        'on' if tab == self.input_tab else 'quiet', 12, radius=8, tab=True)
        if not controller:
            self.keyboard_page()
            self.frame_chrome(618, 588)
            return
        linked = pad.mask is not None
        r.cv.create_oval(*map(r.p, (191, 206.5, 196, 211.5)), fill=MINT if linked else GOLD, outline='')
        r.label(202, 209, '已连接' if linked else '等待连接', 11, MINT if linked else GOLD)
        self.button(373, 193, 101, 32, '恢复默认', partial(self.pad_option, 'keys', DEFAULT.copy()), 'quiet', 12)
        self.button(483, 193, 111, 32, '已启用' if pad.enabled else '已关闭',
                    partial(self.pad_option, 'enabled', not pad.enabled), 'on' if pad.enabled else '', 12, radius=9)
        tips = ('再按收起 · 7 秒', '再按收起 · 15 秒', '跳过本次', '灵动岛 / 箭头 / 隐藏', '长按 1 秒', '长按 1 秒', '再按返回游戏')
        for i, (k, title) in enumerate(ACTIONS.items()):
            y = 236 + i * 36
            if i % 2 == 0:
                self.tile(24, y, 570, 35, PANEL, 8, outline=EDGE)
            r.label(39, y + 17.5, title, 12, GOLD if k == 'menu' else TEXT, bold=True)
            r.label(155, y + 17.5, tips[i], 10.5, GOLD if i >= 4 else DIM)
            editing = pad.edit == k
            label = '松开保存' if pad.peak else '按下新组合…'
            self.button(317, y + 2, 207, 31, label if editing else describe(pad.keys[k]),
                        partial(pad.record, None if editing else k), 'on' if editing else '', 12, radius=7)
            self.button(529, y + 2, 60, 31, '取消' if editing else '解除',
                        partial(pad.record, None) if editing else partial(pad.assign, k, 0), 'quiet', 11, radius=7)
        hint = '先松开所有键，再同时按住 2 至 4 个键' if pad.edit else '点右侧组合改键，菜单里用十字键选择，A 确认，B 返回'
        if pad.mask:
            action = next((ACTIONS[k] for k, m in pad.keys.items() if m == pad.mask), '试按')
            hint = ('录入' if pad.edit else action) + '   ' + describe(pad.mask)[:42]
        self.tile(24, 496, 570, 39, ACTIVE, 10, outline=ACTIVE_EDGE)
        r.label(309, 515.5, hint if pad.mask else pad.message or hint, 12, GOLD_HI, 'center', True)
        r.label(309, 558, '键鼠与手柄可同时用。游戏也会响应手柄，请避开常用组合。', 10.5, DIM, 'center')
        self.frame_chrome(618, 588)

    def switch_input(self, tab: str):
        self.r.pad.record(None)
        self.input_tab = tab

    def keyboard_page(self):
        r, pad = self.r, self.r.pad
        r.label(193, 209, '与手柄同时可用', 11, DIM)
        self.button(483, 193, 111, 32, '已启用' if pad.desktop else '已关闭',
                    partial(self.pad_option, 'desktop', not pad.desktop), 'on' if pad.desktop else '', 12, radius=9)
        r.label(39, 244, '操作', 10.5, MUTED)
        r.label(230, 244, '键盘', 10.5, MUTED, 'center')
        r.label(458, 244, '鼠标', 10.5, MUTED, 'center')
        for i, (action, title) in enumerate(ACTIONS.items()):
            y = 258 + i * 34
            if i % 2 == 0:
                self.tile(24, y, 570, 33, PANEL, 8, outline=EDGE)
            if action in ('mark', 'undo'):
                title = title[:2] + ' · 长按 1 秒'
            r.label(37, y + 16.5, title, 12, GOLD if action == 'menu' else TEXT, bold=True)
            for j, (kind, table) in enumerate(pad.bindings.items()):
                x = 149 + j * 226
                editing = pad.listening == (kind, action)
                fn = partial(r.play.keys.record, kind, action)
                self.button(x, y + 2, 161, 29, '请按下…' if editing else key_name(table[action]),
                            fn, 'on' if editing else '', 11.5, radius=7)
                self.button(x + 163, y + 2, 53, 29, '取消' if editing else '解除',
                            fn if editing else partial(pad.bind_key, kind, action, 0), 'quiet', 11, radius=7)
        hint = '键盘可用字母、数字或功能键，鼠标可用中键、前进键或后退键'
        if pad.listening:
            hint = '按下' + pad.listening[0] + '新键，可搭配 Ctrl / Alt / Shift，Esc 取消'
        self.tile(24, 508, 570, 35, ACTIVE, 10, outline=ACTIVE_EDGE)
        r.label(309, 525.5, pad.message or hint, 11.5, GOLD_HI, 'center', True)
        r.label(309, 562, '菜单内方向键选择，Enter 确认，Esc 返回。游戏也可能响应快捷键。', 10.5, DIM, 'center')

    def records(self, kind):
        if self.page != '记录':
            self.record_previous = self.page
        self.page = '记录'
        self.record_page = 0
        self.record_kind = kind

    def draw_records(self):
        r = self.r
        self.heading('记录与恢复', self.back)
        prior = {row[0] for row in r.history}
        auto = r.history[::-1] + [[n, '旧版推测', ''] for n in reversed(r.inferred) if n not in prior]
        other = [[n, '手动、导入或旧版', ''] for n in reversed(r.done) if n not in prior]
        self.tile(22, 73, 252, 40, SLOT, 10, outline=EDGE, tags='track')
        for i, (kind, group) in enumerate((('自动', auto), ('其他', other))):
            self.button(25 + 128 * i, 76, 118, 34, f'{kind}  {len(group)}', partial(self.records, kind),
                        'on' if self.record_kind == kind else 'quiet', 12, radius=8, tab=True)
        r.label(591, 93, '找回只撤销雷达里的这一条记录', 11, DIM, 'e')
        rows = auto if self.record_kind == '自动' else other
        pages = max(1, (len(rows) + 6) // 7)
        page = self.record_page = min(self.record_page, pages - 1)
        if not rows:
            self.tile(174, 256, 270, 74, PANEL, 12, outline=EDGE)
            r.label(309, 293, '还没有这类记录', 14, DIM, 'center')
        for i, (n, why, stamp) in enumerate(rows[page * 7:page * 7 + 7]):
            y = 125 + i * 56
            is_inf = n in r.inferred
            self.tile(24, y, 570, 52, PANEL, 10, outline=GOLD_EDGE if is_inf else BORDER)
            spot = r.plan.spots.get(n)
            ident = INFO.get(n, {}).get('id', str(n))
            name = r.areas[spot.area] + ' · ' + spot.name[:18] if spot else '历史点位'
            r.label(39, y + 17, name, 13, TEXT, bold=True)
            state = '疑似' if is_inf else '已记'
            r.label(39, y + 37, f'{ident}    {state} · {why}    {stamp}', 11, GOLD if is_inf else DIM)
            self.button(496, y + 8, 82, 36, '找回', partial(r.restore, n), 'link', 12.5, radius=8)
        self.button(25, 533, 94, 34, '‹ 上一页', partial(setattr, self, 'record_page', page - 1) if page else None,
                    '' if page else 'off', 12, radius=8)
        r.label(309, 550, f'{page + 1} / {pages}', 12, DIM, 'center')
        self.button(497, 533, 95, 34, '下一页 ›', partial(setattr, self, 'record_page', page + 1) if page + 1 < pages else None,
                    '' if page + 1 < pages else 'off', 12, radius=8)
        self.frame_chrome(618, 588)

    def city(self, x, y, w, h):
        r = self.r
        if self.map_image is None or self.map_image.width() != r.p(w):
            resized = r.city.resize((r.p(w), r.p(h)), Image.Resampling.LANCZOS)
            self.map_image = ImageTk.PhotoImage(round_image(resized, r.p(12), border=(255, 245, 224, 58), corners=True))
        r.cv.create_image(r.p(x), r.p(y), image=self.map_image, anchor='nw')
        if r.plan.pinned in QUESTS:
            spot = r.plan.spots[r.plan.pinned]
            a, b = x + spot.x * w / 3072, y + spot.y * h / 2048
            r.cv.create_oval(*map(r.p, (a - 10, b - 10, a + 10, b + 10)), outline=GOLD, width=max(1, r.p(1.4)))
            r.cv.create_oval(*map(r.p, (a - 5.5, b - 5.5, a + 5.5, b + 5.5)), fill=GOLD, outline=BG, width=2)
        self.area(x, y, w, h, lambda a, b: r.pick(10 + (a - x) * 254 / w, 99 + (b - y) * 170 / h), 'crosshair', radius=12)

    def locate(self):
        r = self.r
        self.heading(self.mode, self.back)
        r.label(25, 95, '在地图上点一下你的位置', 18, TEXT, bold=True)
        r.label(593, 96, '北朝上  ↑', 11.5, DIM, 'e')
        self.city(24, 128, 570, 380)
        tip = '进入局部地图后，再点一次可以微调。'
        if r.plan.pinned in QUESTS:
            tip = '金色圆点是目标，点击你所在的位置。'
        r.label(24, 548, tip, 12, DIM)
        self.button(442, 526, 152, 44, '用截图定位', r.from_image, 'on', 13.5, radius=10, icon='camera')
        self.frame_chrome(618, 588)

    def task_start(self):
        r = self.r
        r.label(16, 78, '选择你的起点', 15.5, TEXT, bold=True)
        r.label(16, 105, '点地图定位，或直接在右边查攻略。', 11.5, DIM)
        self.city(10, 133, 254, 170)
        self.button(14, 317, 246, 40, '用截图定位', r.from_image, 'on', 13, radius=10, icon='camera')
        self.tile(14, 378, 246, 190, PANEL, 12, outline=BORDER)
        if r.plan.pinned in QUESTS:
            title = r.plan.spots[r.plan.pinned].name
            lines = ['金色圆点是任务的位置。', '在上方地图点出你的位置，', '就能看到距离和方向。']
        else:
            title = '怎么开始？'
            lines = ['点右侧任务，查看攻略。', '点「地图指引」找接取点。', '做完后点「标记完成」。']
        r.label(29, 408, title[:15], 14, GOLD, bold=True)
        for i, line in enumerate(lines):
            if r.plan.pinned not in QUESTS:
                self.tile(28, 439 + i * 38, 20, 20, TILE, 6, outline=BORDER)
                r.label(38, 449 + i * 38, str(i + 1), 10.5, MINT, 'center', True)
                r.label(56, 449 + i * 38, line, 11.5, TEXT)
            else:
                r.label(29, 449 + i * 34, line, 11.5, TEXT)

    def top(self):
        r = self.r
        self.header_bg(0, 0, 274, 42)
        if r.live or r.compact:
            title = '寻宝雷达'
            if r.compact and r.boxes:
                title = r.summary()
            r.label(11, 21, title, 13, TEXT, bold=True)
            state = r.status
            if r.status == '已定位' and not r.under:
                if r.reward_active():
                    state = r.notice
                elif r.reader and r.reader.failed:
                    state = '任务识别不可用'
                elif r.observer.group_blocked:
                    state = '请退开几步' if not r.compact else '稍退几步'
            r.label(202 if r.play.hwnd else 187, 21, state, 10, MINT if r.status == '已定位' else GOLD, 'e')
            if not r.play.hwnd:
                self.button(195, 5, 42, 32, '收起', self.return_bar, 'link', 11, radius=7)
            else:
                self.button(207, 5, 30, 32, '+' if r.compact else '−', partial(setattr, r, 'compact', not r.compact), 'quiet', 17, radius=7)
            self.button(240, 5, 31, 32, '×', r.request_close, 'quiet', 17, radius=7)
            return
        self.button(7, 5, 62, 32, '‹  收起', self.back, 'link', 12, radius=7)
        r.label(137, 21, self.mode, 13.5, TEXT, 'center', True)
        self.button(203, 5, 65, 32, '设置', self.settings, 'quiet', 12, radius=7)

    def layer(self, under):
        r = self.r
        if under:
            r.book.close()
        r.under = under
        r.entry_fix = r.fix if under else None
        r.observer.pending = None

    def controls(self):
        r = self.r
        self.button(10, 47, 48, 25, '3D' if r.perspective else '2D', partial(setattr, r, 'perspective', not r.perspective), size=11, radius=7)
        self.button(64, 47, 78, 25, '回到近景' if r.overview else '看全程', partial(setattr, r, 'overview', not r.overview), size=11, radius=7)
        if r.plan.selected <= set(KINDS):
            r.label(259, 60, '任务参考点', 10.5, DIM, 'e')
        else:
            # 地面/地下分段槽
            self.tile(152, 45, 114, 29, SLOT, 8, outline=EDGE)
            for i, k in enumerate(('地面', '地下')):
                self.button(154 + i * 56, 47, 54, 25, k, partial(self.layer, bool(i)),
                            'on' if r.under == bool(i) else 'quiet', 11, radius=6)
        if r.fix and not r.live:
            self.area(10, 98, 254, 194, r.pick, 'crosshair', radius=10)

    def undo(self):
        r = self.r
        r.atlas.reference = None
        r.restore(r.done[-1])
        r.plan.route.clear()

    def skip(self):
        r = self.r
        if r.boxes[0][1] in QUESTS:
            r.book.close()
        r.plan.skipped.add(r.boxes[0][1])
        r.plan.pinned = None

    def detail(self):
        r = self.r
        if r.book.tab:
            r.book.close()
        elif r.atlas.target in QUESTS:
            r.book.show(r.atlas.target)
        else:
            r.atlas.toggle()

    def book(self):
        r = self.r
        if self.mode != '做任务':
            self.tasks()
        else:
            r.book.switch('附近')

    def footer(self):
        r = self.r
        if r.boxes:
            self.button(10, 465, 79, 30, '换一个', self.skip, 'quiet', 11.5, radius=7)
            label = '收起详情' if r.live else '看路线'
            if not (r.book.tab or r.atlas.expanded):
                label = '看攻略' if r.atlas.target in QUESTS else '看图册'
            self.button(94, 465, 86, 30, label, self.detail, 'link', 11.5, radius=7)
        if r.boxes and r.boxes[0][1] in r.inferred:
            self.button(186, 465, 78, 30, '找回此箱', partial(r.restore_chest, r.boxes[0][1]), 'on', 11, radius=7)
        elif r.done:
            self.button(186, 465, 78, 30, '撤销上次', self.undo, 'quiet', 11, radius=7)
        r.rect(12, 503, 250, 1, EDGE)
        if r.live:
            n = r.tracker.current
            if n and n not in r.done:
                q = QUESTS[n]
                step = r.tracker.step
                tag = '查看攻略' if step is None else f'第 {step + 1} 步'
                title = f"当前 · {q['title'][:10]}   {tag}  ›"
                if step is None:
                    self.button(10, 427, 254, 33, title, partial(r.book.show, n), 'on', 11.5, radius=8)
                else:
                    self.tile(10, 427, 254, 35, ACTIVE, 8, outline=ACTIVE_EDGE)
                    r.label(19, 436, title, 10.5, MINT_HI, bold=True)
                    tip = '下一步  ' + q['steps'][step + 1] if step + 1 < len(q['steps']) else '最后一步，等待游戏提示完成'
                    r.label(19, 453, tip if len(tip) <= 22 else tip[:21] + '…', 10, TEXT)
                    self.area(10, 427, 254, 35, partial(r.book.show, n), radius=8)
            self.button(10, 513, 79, 30, '筛选', self.filters, radius=8)
            self.button(97, 513, 79, 30, '任务', self.book, radius=8)
            self.button(185, 513, 79, 30, '设置', self.settings, radius=8)
            self.button(10, 550, 254, 32, '停用实时', self.stop, 'warn', 12, radius=8)
        else:
            label, fn = ('任务列表', self.book) if self.mode == '做任务' else ('筛选点位', self.filters)
            self.button(10, 518, 122, 39, '重新定位', partial(r.manual, None), radius=9)
            self.button(141, 518, 123, 39, label, fn, radius=9)
            r.label(137, 573, '点击地图可微调起点', 10.5, MUTED, 'center')

    def targets(self, describe):
        r = self.r
        for i, row in enumerate(r.boxes[:3]):
            if i == 2 and r.live and r.tracker.current:
                break
            n = row[1]
            spot = r.plan.spots[n]
            first = i == 0
            y = [324, 392, 427][i]
            h = 62 if first else 33
            if first:
                self.tile(10, y, 254, h, '#282520', 10, outline='#5c5242', bottom='#22201c', glint=(255, 246, 228, 28), outline_bottom='#332f28')
                r.rect(11, y + 14, 2, h - 28, GOLD)
            else:
                self.tile(10, y, 254, h, PANEL, 8, outline=EDGE)
            color = GOLD if first else MUTED
            r.label(25, y + h / 2, str(i + 1), 13.5 if first else 12, color, 'center', True)
            title = spot.name
            if n in r.inferred:
                title = '疑似已开 · ' + title
            r.label(40, y + (20 if first else 16.5), title[:11], 12.5 if first else 11.5, TEXT, bold=first)
            self.area(10, y, 166 if first else 254, h, partial(r.choose, n), radius=10 if first else 8)
            hint = describe(row)
            if first:
                r.label(40, y + 43, hint, 11.5, GOLD, bold=True)
                action = '完成任务' if n in QUESTS else '标记已收'
                if spot.category == '解谜':
                    action = '机关完成'
                if n in r.plan.grids:
                    action = '电网已关'
                elif n in r.plan.grid_near:
                    action = '宝箱已开'
                self.button(177, y + 11, 77, 40, action, partial(r.confirm, n), 'primary', 12, radius=9)
            else:
                r.label(240, y + 16.5, hint, 10.5, DIM, 'e')
                r.label(255, y + 15.5, '›', 14.5, MINT, 'e')

    def route(self):
        r = self.r
        r.rect(274, 0, 344, 588, SIDE)
        self.header_bg(275, 0, 343, 42)
        r.label(291, 21, '路线顺序' if r.plan.enabled else '附近目标', 14.5, TEXT, bold=True)
        self.button(504, 4, 100, 34, '路线设置', self.settings, 'link', 12)
        r.label(291, 64, '点选任意目标，立即设为第一站。', 11.5, DIM)
        for i, row in enumerate(r.boxes[:min(12, len(r.plan.route))]):
            d, n, *_ = row
            spot = r.plan.spots[n]
            y = 88 + i * 39
            if not i:
                self.tile(288, y, 316, 35, ACTIVE, 9, outline=ACTIVE_EDGE, glint=(255, 232, 180, 36))
            else:
                self.tile(288, y, 316, 35, PANEL, 9, outline=EDGE)
            r.label(304, y + 17.5, f'{i + 1:02d}', 11, GOLD if not i else MUTED, bold=True)
            r.label(330, y + 17.5, spot.name[:14], 12, TEXT, bold=not i)
            value = '沿街' + distance(r.next_turn()[0]) if i == 0 and r.walk else distance(d)
            r.label(590, y + 17.5, value + '   ›', 11, GOLD_HI if not i else DIM, 'e', not i)
            self.area(288, y, 316, 35, partial(r.choose, n), radius=9)
        if not r.boxes:
            self.tile(316, 232, 260, 128, PANEL, 12, outline=EDGE)
            r.label(446, 268, '暂无匹配的目标', 14.5, TEXT, 'center', True)
            self.button(372, 298, 148, 40, '重新选择点位', self.filters, 'primary', 12.5, radius=9)

    def draw_page(self):
        if self.floating:
            self.home()
        elif self.page:
            {'筛选': self.options, '更多': self.more, '记录': self.draw_records,
             '手柄': self.controls_page}[self.page]()
        elif not self.r.live and not self.r.fix and not self.r.book.tab:
            self.locate()
        else:
            return False
        return True
