"""悬浮栏、地图和设置共用的点击区域与操作（Cult UI 浅色/深色双主题）。"""
import time
from functools import partial
from PIL import Image, ImageTk, ImageOps
from atlas_data import INFO
from observations import HAS_VISION
from explore import CHESTS, MATERIALS
from navigation import distance
from quests import QUESTS, KINDS
from gamepad import ACTIONS, DEFAULT, MODES, describe, key_name
from guide import Island, compose
from theme import round_image

GROUPS = {
    '宝箱与解谜': (*CHESTS, '节庆箱', '保险箱', '解谜', '密码箱'),
    '采集材料': MATERIALS,
    '街区任务': KINDS,
    '街头收集': ('包裹', '邮筒', '藏品', '木箱', '食物'),
    '战斗挑战': ('强敌', '清剿', '委托', '危机', '噩梦', '悬赏'),
    '城市探索': ('纵向水道', '重启水道', '环流水道', '思维图钉', '地标', '误锁电门', '可疑区域'),
}
PRESETS = (
    ('寻宝', '宝箱与解谜', (*CHESTS, '节庆箱', '保险箱', '解谜', '密码箱')),
    ('采集', '采集材料', MATERIALS),
    ('任务', '街区任务', KINDS),
)


def _style_spec(p: dict, style: str):
    """根据当前浅色/深色主题返回按钮样式元组：(top, bot, fg, out_t, out_b, glint, bold, lip)。"""
    if style == 'primary':
        return (p['primary_top'], p['primary_bot'], p['ink'], p['primary_edge'], p['primary_edge_bot'], p['primary_glint'], True, 1)
    if style == 'gold':
        return (p['primary_top'], p['primary_bot'], p['ink'], p['primary_edge'], p['primary_edge_bot'], p['primary_glint'], True, 1)
    if style == 'on':
        return (p['on_top'], p['on_bot'], p['on_fg'], p['on_edge'], p['on_edge_bot'], p['on_glint'], True, 1 if p['mode'] == 'light' else 0)
    if style == 'quiet':
        return (None, None, p['dim'], None, None, None, False, 0)
    if style == 'link':
        return (None, None, p['accent'], None, None, None, True, 0)
    if style == 'off':
        return (p['tile'], p['tile'], p['muted'], p['edge'], p['edge'], None, False, 0)
    if style == 'warn':
        return (p['warn_bg'], p['warn_bot'], p['warn_fg'], p['warn_edge'], p['warn_edge'], None, True, 0)
    if style == 'circle':
        return (p['circle_bg'], p['circle_bg'], p['circle_fg'], None, None, None, False, 0)
    return (p['btn_top'], p['btn_bot'], p['text'], p['btn_edge'], p['btn_edge_bot'], p['btn_glint'], False, 0)


class Desk:
    WIDTH, BAR, OPEN = 384, 64, 326
    PAGE_W, PAGE_H = 618, 588
    PAGES = ('筛选', '显示', '手柄', '更多', '记录')
    TARGET_CARD = (16, 76, 352, 88)
    KEY = '#010203'

    def __init__(self, r):
        self.r = r
        self.page = '首页'
        self.expanded = self.inspecting = False
        self.issues: list[str] = []
        self.warned: set[str] = set()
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

    def area(self, x, y, w, h, fn, cursor='hand2', radius=10):
        self.hits.append((x, y, w, h, fn, cursor))
        self._radii[(x, y, w, h)] = radius

    def hit(self, x, y):
        return next((box for box in reversed(self.hits)
                     if box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]), None)

    def _draw_ring(self, box, fill_rgba, outline_rgba, tag, stroke=1):
        r = self.r
        x, y, w, h = box[:4]
        rad = self._radii.get((x, y, w, h), 10)
        pw, ph = max(2, r.p(w)), max(2, r.p(h))
        ob = (outline_rgba[0], outline_rgba[1], outline_rgba[2], max(24, outline_rgba[3] // 2))
        img = r.assets.surface(pw, ph, r.p(rad), fill_rgba, outline_rgba,
                               stroke=max(1, r.p(stroke)), outline_bottom=ob)
        r.assets.hold(img)
        r.cv.create_image(r.p(x), r.p(y), image=img, anchor='nw', tags=tag)
        r.motion.ring(tag, box)

    def point(self, event=None):
        r = self.r
        box = self.hit(*r.motion.local(event.x, event.y)) if event else None
        if r.motion.zoom:
            return
        if self.hover == box:
            return
        r.cv.delete('over')
        self.hover = box
        r.cv.configure(cursor=box[5] if box else '')
        if box and box[5] == 'hand2':
            p = r.pal
            self._draw_ring(box, p['hover_fill'], p['hover_edge'], 'over', 1.1)

    def choices(self):
        return sorted((b for b in self.hits if b[5] == 'hand2'), key=lambda b: (b[1] + b[3] / 2, b[0]))

    def select_first(self):
        options = self.choices()
        if self.floating and self.expanded:
            self.selection = self.TARGET_CARD
        else:
            self.selection = options[0][:4] if options else None
        self.highlight()

    def highlight(self):
        r = self.r
        r.cv.delete('selection')
        if not self.selection:
            return
        p = r.pal
        self._draw_ring(self.selection, p['select_fill'], p['select_edge'], 'selection', 1.6)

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

    def tile(self, x, y, w, h, color, radius=10, outline=None, bottom=None, glint=None, tags='',
             outline_bottom=None, glow=None, depth_lip=0):
        r = self.r
        p = r.pal
        if outline is None and color in (p['panel'], p['tile'], p['active'], p['gold_bg'], p['slot']):
            if color == p['active']:
                outline, outline_bottom = p['active_edge'], p['active_edge']
            elif color == p['gold_bg']:
                outline, outline_bottom = p['gold_edge'], p['gold_edge']
            elif color == p['slot']:
                outline, outline_bottom = p['edge'], p['edge']
            else:
                outline, outline_bottom = p['border'], p['border_bot']
        elif outline and outline_bottom is None and color in (p['panel'], p['tile']):
            outline_bottom = p['border_bot']
        if bottom is None and color == p['panel']:
            bottom = p['panel_bot']
        elif bottom is None and color == p['tile']:
            bottom = p['tile_bot']
        img = r.assets.surface(
            r.p(w), r.p(h), r.p(radius), color, outline, bottom, glint,
            stroke=1, outline_bottom=outline_bottom, glow=glow, depth_lip=depth_lip,
            shadow_rgba=p['shadow_rgba'],
        )
        r.assets.hold(img)
        r.cv.create_image(r.p(x), r.p(y), image=img, anchor='nw', tags=tags)

    def button(self, x, y, w, h, label, fn, style='', size=12, radius=10,
               icon: str | None = None, icon_color: str | None = None, tab=False):
        r = self.r
        p = r.pal
        top, bot, fg, out_t, out_b, glint, is_bold, lip = _style_spec(p, style)
        if top:
            self.tile(x, y, w, h, top, radius, outline=out_t, bottom=bot, glint=glint,
                      outline_bottom=out_b, depth_lip=lip, tags='thumb' if tab else '')
            if tab:
                r.cv.tag_raise('thumb', 'track')
        cy = y + (h - lip) / 2
        if icon:
            col = icon_color or (p['accent'] if style in ('', 'on') else fg)
            glyph = r.assets.glyph(icon, r.p(16), col)
            r.assets.hold(glyph)
            if w >= 200:
                ix = x + w / 2 - len(label) * size * 0.5 - 8
                r.cv.create_image(r.p(ix), r.p(cy), image=glyph)
                r.label(ix + 15, cy, label, size, fg, 'w', is_bold)
            else:
                r.cv.create_image(r.p(x + 22), r.p(cy), image=glyph)
                r.label(x + 39, cy, label, size, fg, 'w', is_bold)
        elif label:
            r.label(x + w / 2, cy, label, size, fg, 'center', is_bold, limit=w-10)
        if fn:
            self.area(x, y, w, h, fn, radius=radius)

    def divider(self, x: int, y: int, w: int, diamond: bool = False):
        r = self.r
        img = r.assets.divider(r.p(w), r.p(5), r.pal['mode'])
        r.assets.hold(img)
        r.cv.create_image(r.p(x), r.p(y - 2), image=img, anchor='nw')

    def frame_chrome(self, w: int, h: int, split_x: int | None = None, header_h: int = 59, radius: int = 20):
        r = self.r
        mode = r.pal['mode']
        pw, ph, pr = r.p(w), r.p(h), r.p(radius)
        # 纯色背景交给画布填充，透明键色只在最外层的圆角处出现。
        r.cv.create_rectangle(0, 0, pw, ph, fill=r.pal['bg'], outline='', tags='shell')
        if split_x:
            sx = r.p(split_x)
            r.cv.create_rectangle(sx, 0, pw, ph, fill=r.pal['side'], outline='', tags='shell')
        if header_h:
            header = r.assets.header_bar(pw, r.p(header_h), mode)
            r.cv.create_image(0, 0, image=r.assets.hold(header), anchor='nw', tags='shell')
        if split_x:
            r.cv.create_line(sx, 0, sx, ph, fill=r.pal['edge'], tags='shell')
        r.cv.tag_lower('shell')
        for x, y, image in r.assets.window_edges(pw, ph, pr, mode, self.KEY):
            r.cv.create_image(x, y, image=r.assets.hold(image), anchor='nw', tags='chrome')

    def heading(self, text, back):
        r = self.r
        p = r.pal
        self.button(16, 12, 82, 35, '‹  返回', back, radius=17)
        r.label(309, 29.5, text, 16, p['text'], 'center', True)
        if r.live and self.page != '更多':
            self.button(504, 12, 98, 35, '停止识别', self.stop, 'warn', radius=17)
        elif self.page not in ('更多', '记录', '筛选', '手柄', '显示'):
            self.button(526, 12, 76, 35, '更多设置', self.settings, 'quiet', radius=14)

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

    def environment_tip(self, problem: str) -> None:
        if problem in self.warned:
            return
        self.warned.add(problem)
        self.issues.append(problem)
        r = self.r
        if problem=='OCR':
            r.report('不可用：两种文字识别均未就绪')
            r.notice = '文字识别不可用 · 请检查解压文件'
        else:
            r.report('截屏异常：'+problem)
            r.notice = '画面全黑 · 请用无边框全屏' if problem=='黑屏' else '曝光异常 · 请尝试关闭 Windows HDR'
        r.reward_until = time.monotonic()+6
        r.last_drawn = None

    def issue_card(self) -> None:
        r, p = self.r, self.r.pal
        problem = self.issues[0]
        if problem=='OCR':
            title = '简体中文 OCR 不可用'
            first = '请完整解压新版 ZIP，再启动助手。'
            second = '小地图定位、灵动岛指路、手动和手柄标记不受影响。'
        else:
            title = '连续截到黑屏' if problem=='黑屏' else '小地图曝光异常'
            first = '请用无边框全屏，或关闭 Windows HDR。'
            second = '回到游戏，露出左上角小地图，助手会自动重试。'
        self.button(*self.TARGET_CARD, '', partial(self.issues.pop,0), 'on', radius=16)
        r.label(31, 96, title, 14, p['text'], bold=True)
        r.label(352, 96, '知道了', 12, p['accent'], 'e', True)
        r.label(31, 121, first, 12, p['text'], limit=322)
        r.label(31, 144, second, 12, p['text'], limit=322)

    def home(self):
        r = self.r
        p = r.pal
        open_body = self.expanded or r.slide_job is not None
        height = r.p(self.OPEN if open_body else self.BAR)
        radius = r.p(22 if open_body else 26)
        shell = r.assets.shell(r.p(self.WIDTH), height, radius, p['mode'], r.live)
        r.cv.create_image(0, 0, image=r.assets.hold(shell), anchor='nw', tags='shell')

        emblem = r.assets.emblem(r.p(38), active=r.live, mode=p['mode'])
        r.assets.hold(emblem)
        r.cv.create_image(r.p(14), r.p(13), image=emblem, anchor='nw')

        title, hint = '寻宝雷达', ''
        if r.play.target:
            title = '识别已暂停'
            if r.reward_active() and r.notice.startswith('请'):
                hint = r.notice
        elif r.live:
            title = '识别已暂停' if r.fix else '等待游戏'
            if r.status == '截取失败':
                title, hint = '定位失败', '请检查游戏窗口'
        r.label(61, 22 if hint else 32, title, 14.5, p['text'], bold=True)
        if hint:
            r.label(61, 43, hint, 10.5, p['gold'], limit=82 if r.play.target else 96)

        if r.play.target:
            key = self.shortcut_hint('menu').replace(' ', '')
            if key and len(key) <= 11:
                self.button(147, 10, 93, 44, '', r.play.resume, 'primary', radius=20)
                r.label(193.5, 23, '返回游戏', 12.5, p['ink'], 'center', True)
                r.label(193.5, 40, key, 10, p['ink'], 'center', limit=84)
            else:
                self.button(147, 10, 93, 44, '返回游戏', r.play.resume, 'primary', 13, radius=20)
            self.button(242, 13, 72, 38, '停止识别', self.stop, 'quiet', 12, radius=14)
        else:
            self.button(161, 13, 92, 38, '停止识别' if r.live else '开启识别',
                        self.toggle_live, 'warn' if r.live else 'primary', 13, radius=19)
            self.button(260, 13, 57, 38, '收起' if self.expanded else '展开菜单', self.fold, '', 11.5, radius=19)
        # Family Drawer 同款圆形柔和顶角小按钮
        self.button(320, 19, 26, 26, '−', r.minimize, 'circle', 15, radius=13)
        self.button(350, 19, 26, 26, '×', r.request_close, 'circle', 16, radius=13)

        if not open_body:
            return
        self.divider(18, 66, 348)
        if self.issues:
            self.issue_card()
        else:
            self.target_card()
        self.menu_links()
        if r.slide_job is not None:
            # 窗口负责裁剪整张背景，动画只移动底部两角和细边。
            edge = r.assets.slide_edge(r.p(self.WIDTH), radius, p['mode'], self.KEY)
            r.cv.create_image(0, r.slide_height, image=r.assets.hold(edge), anchor='sw', tags='slide_edge')

    def menu_links(self):
        r, p = self.r, self.r.pal
        entries = (
            ('display', '悬浮窗显示与样式', self.display),
            ('pad', '快捷键设置', self.controller),
            ('gear', '更多设置', self.settings),
        )
        for i, (icon, title, fn) in enumerate(entries):
            x, y, width = (16, 174, 352) if i == 0 else (16 + (i - 1) * 181, 234, 171)
            self.button(x, y, width, 54, '', fn, radius=13)
            cy = y + 27
            if icon == 'pad' and r.live and not r.play.target:
                menu_key = self.shortcut_hint('menu')
                key = menu_key or self.shortcut_hint('map')
                if key and len(key) <= 14:
                    cy = y + 17
                    r.label(x + 13, y + 38, '菜单键' if menu_key else '地图键', 11, p['dim'])
                    r.label(x + 158, y + 38, key, 11, p['text'], 'e', True, limit=99)
            glyph = r.assets.glyph(icon, r.p(18), p['icon_' + icon])
            r.cv.create_image(r.p(x + 22), r.p(cy), image=r.assets.hold(glyph))
            r.label(x + 40, cy, title, 13.5, p['text'], bold=True)
            r.label(x + width - 17, cy - 1, '›', 16, p['dim'], 'center')
        if r.live:
            self.button(16, 290, 115, 30, '查看定位  ›', self.inspect, 'link', 12)
        else:
            tip = f'已确认 {len(r.done)}'
            if r.inferred:
                tip += f'  ·  疑似 {len(r.inferred)}'
            r.label(18, 305, tip, 11.5, p['dim'], limit=215)
        self.button(257, 290, 111, 30, '记录与恢复  ›', partial(self.records, '自动'), 'link', 12)

    def shortcut_hint(self, action: str) -> str:
        pad = self.r.pad
        keys = [key_name(t[action]) for t in pad.bindings.values() if pad.desktop and t[action]]
        if pad.enabled and pad.keys[action]:
            keys.append(describe(pad.keys[action]))
        return min(keys, key=len, default='')

    def target_card(self):
        r, p = self.r, self.r.pal
        active = [k for k in r.plan.categories if k in r.plan.selected]
        if not r.pad.chests:
            active = [k for k in active if k not in (*CHESTS, '节庆箱', '保险箱', '密码箱')]
        if not active:
            title = '宝箱探查已关闭'
        elif set(active) == set(CHESTS):
            title = '基础、精工、珍藏宝箱'
        else:
            names = active[:3]
            while len(names) > 1:
                summary = '、'.join(names)
                if len(summary) <= (11 if len(names) == len(active) else 8):
                    break
                names.pop()
            title = '、'.join(names)
            if len(active) > len(names):
                title += f'等 {len(active)} 类'
        self.button(*self.TARGET_CARD, '', self.filters, 'on', radius=16)
        r.label(31, 100, '当前目标', 14, p['accent'], bold=True)
        r.label(31, 134, title, 17, p['text'], bold=True, limit=208)
        self.button(247, 96, 107, 46, '筛选目标', None, 'primary', 15, radius=23)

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
        elif self.page in ('更多', '筛选', '显示'):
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

    def display(self):
        self.previous, self.page = self.page, '显示'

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
        self.r.save_filters()
        if bar:
            self.return_bar()

    def apply_preset(self, group: str, items: tuple[str, ...]):
        valid = {item for item in items if item in self.r.plan.categories}
        if valid:
            self.draft = valid
            self.group = group

    def options(self):
        r = self.r
        p = r.pal
        self.heading('筛选指引目标', self.back)
        r.label(24, 92, '选择要找的目标类型', 16, p['text'], bold=True)
        for i, (label, group, items) in enumerate(PRESETS):
            valid = {item for item in items if item in r.plan.categories}
            if not valid:
                continue
            self.button(200 + 72 * i, 76, 66, 32, label, partial(self.apply_preset, group, items),
                        'on' if self.draft == valid else '', 12, radius=16)
        self.button(422, 76, 84, 32, '全选所有组', partial(self.draft.update, r.plan.categories), 'quiet', 12)
        self.button(511, 76, 84, 32, '清空所有组', self.draft.clear, 'quiet', 12)
        available = {k: [item for item in items if item in r.plan.categories] for k, items in GROUPS.items()}
        for i, (group, items) in enumerate(available.items()):
            y = 132 + 55 * i
            active = group == self.group
            self.tile(24, y, 159, 48, p['active'] if active else p['panel'], 13,
                      outline=p['active_edge'] if active else p['border'],
                      depth_lip=1 if (active and p['mode'] == 'light') else 0)
            if active:
                r.rect(26, y + 15, 2.5, 18, p['accent'])
            r.label(40, y + 24, group, 13, p['text'] if active else p['dim'], bold=active)
            count = len(self.draft.intersection(items))
            if count:
                self.tile(146, y + 13, 26, 22, p['slot'] if active else p['tile'], 8)
                r.label(159, y + 24, str(count), 11, p['text'], 'center', True)
            self.area(24, y, 159, 48, partial(setattr, self, 'group', group), radius=13)
        items = available[self.group]
        self.tile(198, 132, 396, 323, p['panel'], 16)
        r.label(218, 165, self.group, 15.5, p['text'], bold=True)
        self.button(476, 147, 106, 35, '只保留这一组', partial(setattr, self, 'draft', set(items)), 'link', 12.5)
        for i, k in enumerate(items):
            selected = k in self.draft
            x, y = 218 + i % 2 * 183, 199 + i // 2 * 57
            self.button(x, y, 172, 46, k + '宝箱' if k in CHESTS else k,
                        partial(self.draft.symmetric_difference_update, {k}), 'on' if selected else '', 12.5, radius=13)
            if selected:
                r.cv.create_line(*map(r.p, (x+15, y+23, x+19, y+27, x+26, y+19)),
                                 fill=p['gold'] if p['mode']=='dark' else p['mint_hi'], width=max(2,r.p(2)))
        if self.group == '街区任务':
            r.label(218, 335, '自动跟随游戏任务栏', 13, p['text'], bold=True)
            r.label(218, 364, '勾选差事或轶闻并应用筛选，开启实时识别。', 12, p['dim'])
            r.label(218, 390, '在游戏里追踪任务，助手会自动显示对应攻略。', 12, p['dim'])
            r.label(218, 416, '流言按地图范围指引。', 11, p['dim'])
        hint = '可跨组多选。打勾的目标会显示在地图和雷达上，点「应用筛选」生效。'
        if not r.pad.chests and self.draft.intersection((*CHESTS, '节庆箱', '保险箱', '密码箱')):
            hint = '宝箱探查已关。请在「悬浮窗显示与样式」中开启宝箱探查。'
        r.label(25, 480, hint, 11.5, p['dim'])
        self.divider(24, 504, 570)
        r.label(25, 542, f'已选 {len(self.draft)} 类' if self.draft else '请至少选一类点位', 14,
                p['text'] if self.draft else p['dim'], bold=True)
        self.button(402, 519, 192, 46, '应用筛选', self.apply if self.draft else None,
                    'primary' if self.draft else 'off', 14, radius=23)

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

    def preference(self, x, y, title, detail, owner, attr, yes='开启', no='关闭'):
        r = self.r
        p = r.pal
        val = getattr(owner, attr)
        r.label(x, y - 9, title, 12.5, p['text'], bold=True)
        r.label(x, y + 10, detail, 10.5, p['dim'])
        self.tile(381, y - 17, 191, 34, p['slot'], 17)
        self.button(384, y - 14, 90, 28, no, partial(setattr, owner, attr, False),
                    'on' if not val else 'quiet', 11.5, radius=14)
        self.button(479, y - 14, 90, 28, yes, partial(setattr, owner, attr, True),
                    'on' if val else 'quiet', 11.5, radius=14)

    def more(self):
        r = self.r
        p = r.pal
        self.heading('更多设置', self.back)
        self.button(287, 75, 140, 34, '快捷键设置  ›', self.controller, 'on', 12.5, radius=17)
        r.label(27, 92, '地图与路线', 14, p['text'], bold=True)
        self.button(449, 75, 144, 34, '记录与恢复  ›', partial(self.records, '自动'), 'link', 12.5, radius=12)

        # Texture Card 1：地图与路线
        self.tile(24, 114, 570, 142, p['panel'], 16)
        self.preference(43, 138, '目标排序', '选「规划路线」会把附近多个目标串成一条路', r.plan, 'enabled', '规划路线', '距离最近')
        r.rect(43, 161, 529, 1, p['edge'])
        self.preference(43, 184, '优先找珍藏宝箱', '附近有珍藏时，可能先去较远的那只', r.plan, 'prefer')
        r.rect(43, 207, 529, 1, p['edge'])
        if HAS_VISION or r.inferred:
            self.preference(43, 230, f'隐藏疑似已开（{len(r.inferred)}）', '只隐藏，不算作已收', r, 'filtering')
        else:
            r.label(43, 230, '按奖励和交互文字记录，不根据图标消失推测。', 11.5, p['dim'])
        if r.inferred:
            n = r.inferred[-1]
            self.button(221, 216, 139, 28, '找回 ' + INFO.get(n, {}).get('id', str(n)),
                        partial(r.restore_chest, n), 'link', 11.5)

        self.tile(24, 270, 570, 102, p['panel'], 16)
        r.label(43, 303, '实时定位' if r.live else '离线地图', 14, p['text'], bold=True)
        if r.live:
            detail = '查看最近一次定位和附近路线' if r.fix else '切回游戏，露出小地图后自动定位'
        else:
            detail = '手选起点或用截图定位，也可离线查攻略'
            self.button(286, 300, 120, 42, '离线任务簿  ›', self.tasks, 'link', 12.5, radius=18)
        r.label(43, 335, detail, 11.5, p['dim'])
        self.button(415, 300, 154, 42, '查看定位  ›' if r.live else '打开地图  ›',
                    self.inspect, 'on', 13, radius=18)

        # Texture Card 3：进度备份
        self.tile(24, 384, 570, 68, p['panel'], 16)
        r.label(43, 408, 'Gucia Library 进度文件', 13, p['text'], bold=True)
        r.label(43, 430, '导入合并已收项，导出 JSON 可在网站导入', 10.5, p['dim'])
        self.button(358, 400, 100, 36, '导入进度', partial(r.transfer, True), radius=12)
        self.button(466, 400, 103, 36, '导出进度', partial(r.transfer, False), radius=12)

        self.button(24, 462, 160, 36, '更新地图包', r.update_map, radius=12)
        self.button(192, 462, 186, 36, '打开数据文件夹', r.open_data, radius=12)
        label = '内置识别优先' if r.pad.ocr=='ONNX' else 'Windows 识别优先'
        if r.reader and r.reader.failed:
            label = '识别不可用'
        elif r.last_engine and r.last_engine!=r.pad.ocr:
            label = '已回退到'+('内置识别' if r.last_engine=='ONNX' else 'Windows')
        self.button(386, 462, 208, 36, label+' · 切换', r.switch_ocr, size=11.5, radius=12)
        self.tile(24, 508, 570, 64, p['panel'], 16, outline=p['warn_edge'] if r.live else p['border'])
        r.label(43, 528, '实时模式会读取游戏画面，存在封号风险。', 12, p['text'], bold=True)
        r.label(43, 551, '默认关闭。手动地图与任务攻略可离线使用。', 10.5, p['dim'])
        self.button(443, 516, 126, 46, '停止识别' if r.live else '开启识别…', self.toggle_live, 'warn', 12.5, radius=20)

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

    def display_page(self):
        r = self.r
        p = r.pal
        pad = r.pad
        self.heading('悬浮窗显示与样式', self.back)
        r.label(25, 77, '游戏内显示', 13, p['text'], bold=True)
        detail = {'精简': '方向和距离，靠近时弹出实景图', '仅箭头': '只留方向，按攻略键可看实景图',
                  '完整面板': '常驻地图和附近目标列表'}
        r.label(25, 97, detail[pad.mode], 11, p['dim'])
        self.tile(249, 67, 349, 38, p['slot'], 19)
        for i, mode in enumerate(MODES):
            title = '灵动岛' if mode == '精简' else mode
            self.button(253 + 115 * i, 70, 110, 32, title, partial(self.pad_option, 'mode', mode),
                        'on' if pad.mode == mode else 'quiet', 12, radius=16)
        if self.hud_preview is None or self.hud_preview.width() != r.p(570):
            pic = ImageOps.fit(r.streets.crop((2650, 1100, 4190, 1380)), (r.p(570), r.p(65)), Image.Resampling.LANCZOS)
            self.hud_preview = ImageTk.PhotoImage(round_image(pic, r.p(14), border=p['img_border']))
        r.cv.create_image(r.p(24), r.p(114), image=self.hud_preview, anchor='nw')
        plain = pad.mode == '仅箭头'
        head = Island(r.scale).header('' if plain else '精工宝箱   约36米', 20, -36)
        self.island_preview = ImageTk.PhotoImage(compose(head, None, 0.0, plain))
        r.cv.create_image(r.p(309), r.p(146), image=self.island_preview)
        if pad.mode == '完整面板':
            self.tile(472, 121, 112, 51, p['panel'], 11, outline=p['active_edge'])
            r.label(528, 137, '寻宝雷达', 11, p['text'], 'center', True)
            r.label(528, 157, '右侧常驻', 10.5, p['mint'], 'center')

        r.label(26, 211, '游戏内指引', 14, p['text'], bold=True)
        self.tile(24, 233, 570, 213, p['panel'], 16)
        switches = (
            ('宝箱探查', '关闭后停止找宝箱和自动记开箱，任务和机关仍可指引',
             pad.chests, partial(r.toggle_option, 'chests')),
            ('显示区域名', '在地表显示所在街区，地下和仅箭头模式不显示',
             pad.region, partial(r.toggle_option, 'region')),
            ('常驻方向指引', '仅本次生效。关闭后仍会识别，可用快捷键查看地图',
             r.hud, partial(setattr, r, 'hud', not r.hud)),
        )
        for i, (title, detail, enabled, action) in enumerate(switches):
            y = 268 + 71 * i
            if i:
                r.rect(43, y - 35, 529, 1, p['edge'])
            self.area(25, y - 34, 568, 68, action, radius=15)
            r.label(43, y - 11, title, 13.5, p['text'], bold=True)
            r.label(43, y + 12, detail, 11, p['dim'])
            r.label(514, y, '开' if enabled else '关', 12, p['text'] if enabled else p['dim'], 'e')
            self.tile(526, y - 12, 44, 24, p['switch_on'] if enabled else p['switch_off'], 12)
            x = 549 if enabled else 529
            knob = p['switch_knob_on'] if enabled else p['switch_knob_off']
            r.cv.create_oval(*map(r.p, (x, y - 9, x + 18, y + 9)), fill=knob, outline='')

        self.tile(24, 462, 570, 90, p['panel'], 16)
        r.label(43, 495, '界面配色', 13.5, p['text'], bold=True)
        r.label(43, 518, '切换后立即生效，下次启动沿用', 11, p['dim'])
        self.tile(347, 486, 225, 42, p['slot'], 21)
        for i, (key, title) in enumerate((('dark', '柔雾深色'), ('light', '纯净浅色'))):
            self.button(350 + 110 * i, 489, 109, 36, title, partial(r.set_theme, key),
                        'on' if p['mode'] == key else 'quiet', 12.5, radius=18)

    def controls_page(self):
        r, p, pad = self.r, self.r.pal, self.r.pad
        self.heading('快捷键设置', self.back)
        controller = self.input_tab == '手柄'
        self.tile(21, 80, 158, 38, p['slot'], 19, tags='track')
        for i, tab in enumerate(('手柄', '键鼠')):
            self.button(24 + 78 * i, 83, 74, 32, tab, partial(self.switch_input, tab),
                        'on' if tab == self.input_tab else 'quiet', 12, radius=16, tab=True)
        if not controller:
            self.keyboard_page()
            return
        linked = pad.mask is not None
        r.cv.create_oval(*map(r.p, (191, 96.5, 196, 101.5)), fill=p['mint'] if linked else p['gold'], outline='')
        r.label(202, 99, '已连接' if linked else '等待连接', 11, p['mint'] if linked else p['dim'])
        self.button(373, 83, 101, 32, '重置手柄键位', partial(self.pad_option, 'keys', DEFAULT.copy()), 'quiet', 12)
        self.button(483, 83, 111, 32, '停用手柄快捷键' if pad.enabled else '启用手柄快捷键',
                    partial(self.pad_option, 'enabled', not pad.enabled), 'on' if pad.enabled else '', 12, radius=16)
        tips = ('看附近路线，7 秒后收起', '看实景或步骤，15 秒后收起', '跳过，不记为已收', '灵动岛 / 箭头 / 隐藏',
                '长按 1 秒记为已收', '长按 1 秒让目标重新显示', '15 秒内长按 1 秒补记', '打开菜单，再按回游戏')
        for i, (k, title) in enumerate(ACTIONS.items()):
            y = 128 + i * 45
            if i % 2 == 0:
                self.tile(24, y, 570, 44, p['panel'], 13)
            r.label(39, y + 24, title, 12, p['text'], bold=True)
            r.label(146, y + 24, tips[i], 10.5, p['gold'] if i >= 4 else p['dim'], limit=166)
            editing = pad.edit == k
            label = '松开保存' if pad.peak else '按下新组合…'
            binding = describe(pad.keys[k]) if pad.keys[k] else '点击绑定'
            self.button(317, y + 5, 207, 38, label if editing else binding,
                        partial(pad.record, None if editing else k), 'on' if editing else '', 11.5, radius=12)
            if editing or pad.keys[k]:
                self.button(529, y + 5, 60, 38, '取消' if editing else '解除',
                            partial(pad.record, None) if editing else partial(pad.assign, k, 0), 'quiet', 11, radius=9)
        hint = '先松开所有键，再同时按住 2 至 4 个键' if pad.edit else '点右侧组合改键，菜单里用十字键选择，A 确认，B 返回'
        if pad.mask:
            action = next((ACTIONS[k] for k, m in pad.keys.items() if m == pad.mask), '试按')
            hint = ('录入' if pad.edit else action) + '   ' + describe(pad.mask)[:42]
        self.tile(24, 496, 570, 39, p['panel'], 13, outline=p['border_hi'])
        r.label(309, 515.5, hint if pad.mask else pad.message or hint, 12, p['text'], 'center', True)
        r.label(309, 558, '键鼠与手柄可同时用。游戏也会响应手柄，请避开常用组合。', 10.5, p['dim'], 'center')

    def switch_input(self, tab: str):
        self.r.pad.record(None)
        self.input_tab = tab

    def keyboard_page(self):
        r, pad = self.r, self.r.pad
        p = r.pal
        r.label(193, 99, '与手柄同时可用', 11, p['dim'])
        self.button(483, 83, 111, 32, '停用键鼠快捷键' if pad.desktop else '启用键鼠快捷键',
                    partial(self.pad_option, 'desktop', not pad.desktop), 'on' if pad.desktop else '', 12, radius=16)
        r.label(39, 138, '操作', 10.5, p['muted'])
        r.label(230, 138, '键盘', 10.5, p['muted'], 'center')
        r.label(458, 138, '鼠标', 10.5, p['muted'], 'center')
        for i, (action, title) in enumerate(ACTIONS.items()):
            y = 154 + i * 43
            if i % 2 == 0:
                self.tile(24, y, 570, 43, p['panel'], 13)
            if action in ('mark', 'undo', 'recover'):
                title = '补记刚才 · 1 秒' if action=='recover' else title[:2] + ' · 长按 1 秒'
            r.label(37, y + 23, title, 12, p['text'], bold=True, limit=107)
            for j, (kind, table) in enumerate(pad.bindings.items()):
                x = 149 + j * 226
                editing = pad.listening == (kind, action)
                fn = partial(r.play.keys.record, kind, action)
                binding = key_name(table[action]) if table[action] else '点击绑定'
                self.button(x, y + 5, 161, 36, '请按下…' if editing else binding,
                            fn, 'on' if editing else '', 11.5, radius=11)
                if editing or table[action]:
                    self.button(x + 163, y + 5, 53, 36, '取消' if editing else '解除',
                                fn if editing else partial(pad.bind_key, kind, action, 0), 'quiet', 11, radius=9)
        hint = '补记刚才宝箱：15 秒内长按 1 秒，仅确认刚才的箱子。'
        if pad.listening:
            hint = '按下' + pad.listening[0] + '新键，可搭配 Ctrl / Alt / Shift，Esc 取消'
        self.tile(24, 508, 570, 35, p['panel'], 12, outline=p['border_hi'])
        r.label(309, 525.5, pad.message or hint, 11.5, p['text'], 'center', True)
        r.label(309, 562, '菜单内方向键选择，Enter 确认，Esc 返回。游戏也可能响应快捷键。', 10.5, p['dim'], 'center')

    def records(self, kind):
        if self.page != '记录':
            self.record_previous = self.page
        self.page = '记录'
        self.record_page = 0
        self.record_kind = kind

    def draw_records(self):
        r = self.r
        p = r.pal
        self.heading('记录与恢复', self.back)
        if r.deferred:
            self.button(124, 533, 132, 34, f'清空延后（{len(r.deferred)}）', r.clear_deferred, 'link', 12)
        self.button(362, 533, 124, 34, '导出诊断摘要', r.export_diagnosis, 'link', 12)
        prior = {row[0] for row in r.history}
        manual = {row[0]:row for row in r.history if row[1]=='快捷补记'}
        auto = [row for row in reversed(r.history) if row[0] not in manual]
        auto += [[n, '旧版推测', ''] for n in reversed(r.inferred) if n not in prior]
        other = [manual.get(n,[n,'手动、导入或旧版','']) for n in reversed(r.done)
                 if n not in r.linked and (n not in prior or n in manual)]
        self.tile(22, 73, 252, 40, p['slot'], 20, tags='track')
        for i, (kind, title, group) in enumerate((('自动', '识别与推测', auto), ('其他', '手动与导入', other))):
            self.button(25 + 128 * i, 76, 118, 34, f'{title}  {len(group)}', partial(self.records, kind),
                        'on' if self.record_kind == kind else 'quiet', 12, radius=17, tab=True)
        summary = r.diagnostics.summary() if self.record_kind=='自动' else ''
        r.label(591, 93, summary or '点「找回」让目标重新显示，不影响游戏进度',
                11, p['dim'], 'e',limit=296)
        rows = auto if self.record_kind == '自动' else other
        pages = max(1, (len(rows) + 6) // 7)
        page = self.record_page = min(self.record_page, pages - 1)
        if not rows:
            self.tile(144, 250, 330, 86, p['panel'], 16)
            hint = '识别到开箱或任务完成后，来这里核对' if self.record_kind == '自动' else '手动标记、导入和旧版记录会显示在这里'
            r.label(309, 281, '暂无记录', 14, p['text'], 'center', True)
            r.label(309, 306, hint, 11.5, p['dim'], 'center')
        for i, (n, why, stamp) in enumerate(rows[page * 7:page * 7 + 7]):
            y = 125 + i * 56
            is_inf = n in r.inferred
            self.tile(24, y, 570, 52, p['panel'], 13, outline=p['gold_edge'] if is_inf else p['border'])
            spot = r.plan.spots.get(n)
            ident = INFO.get(n, {}).get('id', str(n))
            name = r.areas[spot.area] + ' · ' + spot.name[:18] if spot else '历史点位'
            r.label(39, y + 17, name, 13, p['text'], bold=True)
            state = '疑似' if is_inf else '已记'
            r.label(39, y + 37, f'{ident}    {state} · {why}    {stamp}', 11, p['gold'] if is_inf else p['dim'],
                    limit=450)
            self.button(496, y + 8, 82, 36, '找回', partial(r.restore, n), 'link', 12.5, radius=10)
        self.button(25, 533, 94, 34, '‹ 上一页', partial(setattr, self, 'record_page', page - 1) if page else None,
                    '' if page else 'off', 12, radius=17)
        r.label(309, 550, f'{page + 1} / {pages}', 12, p['dim'], 'center')
        self.button(497, 533, 95, 34, '下一页 ›', partial(setattr, self, 'record_page', page + 1) if page + 1 < pages else None,
                    '' if page + 1 < pages else 'off', 12, radius=17)

    def city(self, x, y, w, h):
        r = self.r
        p = r.pal
        if self.map_image is None or self.map_image.width() != r.p(w):
            resized = r.city.resize((r.p(w), r.p(h)), Image.Resampling.LANCZOS)
            self.map_image = ImageTk.PhotoImage(round_image(resized, r.p(15), border=p['img_border']))
        r.cv.create_image(r.p(x), r.p(y), image=self.map_image, anchor='nw')
        if r.plan.pinned in QUESTS:
            spot = r.plan.spots[r.plan.pinned]
            a, b = x + spot.x * w / 3072, y + spot.y * h / 2048
            r.cv.create_oval(*map(r.p, (a - 10, b - 10, a + 10, b + 10)), outline='#f5d38c', width=max(1, r.p(1.5)))
            r.cv.create_oval(*map(r.p, (a - 5.5, b - 5.5, a + 5.5, b + 5.5)), fill='#f5d38c', outline='#18181b', width=2)
        self.area(x, y, w, h, lambda a, b: r.pick(10 + (a - x) * 254 / w, 99 + (b - y) * 170 / h), 'crosshair', radius=15)

    def locate(self):
        r = self.r
        p = r.pal
        self.heading(self.mode, self.back)
        r.label(25, 95, '在地图上点一下你的位置', 18, p['text'], bold=True)
        r.label(593, 96, '北朝上  ↑', 11.5, p['dim'], 'e')
        self.city(24, 128, 570, 380)
        tip = '进入局部地图后，再点一次可以微调。'
        if r.plan.pinned in QUESTS:
            tip = '金色圆点是目标，点击你所在的位置。'
        r.label(24, 548, tip, 12, p['dim'])
        self.button(442, 526, 152, 44, '用截图定位', r.from_image, 'on', 13, radius=22,
                    icon='camera', icon_color=p['icon_cam'])
        self.frame_chrome(618, 588)

    def task_start(self):
        r = self.r
        p = r.pal
        r.label(16, 78, '选择你的起点', 15.5, p['text'], bold=True)
        r.label(16, 105, '点地图定位，或直接在右边查攻略。', 11.5, p['dim'])
        self.city(10, 133, 254, 170)
        self.button(14, 317, 246, 40, '用截图定位', r.from_image, 'on', 12.5, radius=20,
                    icon='camera', icon_color=p['icon_cam'])
        self.tile(14, 378, 246, 190, p['panel'], 16)
        if r.plan.pinned in QUESTS:
            title = r.plan.spots[r.plan.pinned].name
            lines = ['金色圆点是任务的位置。', '在上方地图点出你的位置，', '就能看到距离和方向。']
        else:
            title = '怎么开始？'
            lines = ['点右侧任务，查看攻略。', '点「地图指引」找接取点。', '做完后点「标记完成」。']
        r.label(29, 408, title[:15], 13.5, p['text'], bold=True)
        for i, line in enumerate(lines):
            if r.plan.pinned not in QUESTS:
                self.tile(28, 439 + i * 38, 20, 20, p['tile'], 7)
                r.label(38, 449 + i * 38, str(i + 1), 10.5, p['text'], 'center', True)
                r.label(56, 449 + i * 38, line, 11.5, p['dim'])
            else:
                r.label(29, 449 + i * 34, line, 11.5, p['dim'])

    def top(self):
        r = self.r
        p = r.pal
        if r.live or r.compact:
            title = '寻宝雷达'
            if r.compact and r.boxes:
                title = r.summary()
            r.label(14, 21, title, 13, p['text'], bold=True)
            state = r.status
            if r.status == '已定位' and not r.under:
                if r.reward_active():
                    state = r.notice
                elif r.reader and r.reader.failed:
                    state = '任务识别不可用'
                elif r.observer.group_blocked:
                    state = '请退开几步' if not r.compact else '稍退几步'
            r.label(202 if r.play.hwnd else 187, 21, state, 10, p['mint'] if r.status == '已定位' else p['gold'], 'e')
            if not r.play.hwnd:
                self.button(195, 5, 42, 32, '收起', self.return_bar, 'link', 11, radius=9)
            else:
                self.button(207, 7, 28, 28, '+' if r.compact else '−', partial(setattr, r, 'compact', not r.compact), 'circle', 16, radius=14)
            self.button(240, 7, 28, 28, '×', r.request_close, 'circle', 16, radius=14)
            return
        self.button(7, 5, 62, 32, '‹  收起', self.back, 'link', 12, radius=9)
        r.label(137, 21, self.mode, 13.5, p['text'], 'center', True)
        self.button(203, 5, 65, 32, '设置', self.settings, 'quiet', 12, radius=9)

    def layer(self, under):
        r = self.r
        if under:
            r.book.close()
        r.under = under
        r.entry_fix = r.fix if under else None
        r.observer.pending = None

    def controls(self):
        r = self.r
        p = r.pal
        self.button(10, 47, 48, 25, '切到2D' if r.perspective else '切到3D', partial(setattr, r, 'perspective', not r.perspective), size=11, radius=12)
        self.button(64, 47, 78, 25, '回到近景' if r.overview else '看全程', partial(setattr, r, 'overview', not r.overview), size=11, radius=12)
        if r.plan.selected <= set(KINDS):
            r.label(259, 60, '任务参考点', 10.5, p['dim'], 'e')
        else:
            self.tile(152, 45, 114, 29, p['slot'], 14)
            for i, k in enumerate(('地面', '地下')):
                self.button(154 + i * 56, 47, 54, 25, k, partial(self.layer, bool(i)),
                            'on' if r.under == bool(i) else 'quiet', 11, radius=12)
        if r.fix and not r.live:
            self.area(10, 98, 254, 194, r.pick, 'crosshair', radius=12)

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
        p = r.pal
        if r.boxes:
            self.button(10, 465, 79, 30, '跳过此处', self.skip, 'quiet', 11.5, radius=10)
            label = '收起详情' if r.live else '看路线'
            if not (r.book.tab or r.atlas.expanded):
                label = '看攻略' if r.atlas.target in QUESTS else '看图册'
            self.button(94, 465, 86, 30, label, self.detail, 'link', 11.5, radius=10)
        if r.boxes and r.boxes[0][1] in r.inferred:
            self.button(186, 465, 78, 30, '找回此箱', partial(r.restore_chest, r.boxes[0][1]), 'on', 11, radius=10)
        elif r.done:
            self.button(186, 465, 78, 30, '撤销上次', self.undo, 'quiet', 11, radius=10)
        self.divider(12, 503, 250)
        if r.live:
            n = r.tracker.current
            if n and n not in r.done:
                q = QUESTS[n]
                step = r.tracker.step
                tag = '查看攻略' if step is None else f'第 {step + 1} 步'
                title = f"当前 · {q['title'][:10]}   {tag}  ›"
                if step is None:
                    self.button(10, 427, 254, 33, title, partial(r.book.show, n), 'on', 11.5, radius=11)
                else:
                    self.tile(10, 427, 254, 35, p['active'], 11)
                    r.label(19, 436, title, 10.5, p['text'], bold=True)
                    tip = '下一步  ' + q['steps'][step + 1] if step + 1 < len(q['steps']) else '最后一步，等待游戏提示完成'
                    r.label(19, 453, tip if len(tip) <= 22 else tip[:21] + '…', 10, p['dim'])
                    self.area(10, 427, 254, 35, partial(r.book.show, n), radius=11)
            self.button(10, 513, 123, 30, '筛选目标', self.filters, radius=10)
            self.button(141, 513, 123, 30, '设置', self.settings, radius=10)
            self.button(10, 550, 254, 32, '停止识别', self.stop, 'warn', 12, radius=16)
        else:
            label, fn = ('任务列表', self.book) if self.mode == '做任务' else ('筛选点位', self.filters)
            self.button(10, 518, 122, 39, '重新定位', partial(r.manual, None), radius=12)
            self.button(141, 518, 123, 39, label, fn, radius=12)
            r.label(137, 573, '点击地图可微调起点', 10.5, p['muted'], 'center')

    def targets(self, describe):
        r = self.r
        p = r.pal
        for i, row in enumerate(r.boxes[:3]):
            if i == 2 and r.live and r.tracker.current:
                break
            n = row[1]
            spot = r.plan.spots[n]
            first = i == 0
            y = [324, 392, 427][i]
            h = 62 if first else 33
            if first:
                self.tile(10, y, 254, h, p['panel'], 14, outline=p['border_hi'],
                          depth_lip=1 if p['mode'] == 'light' else 0)
            else:
                self.tile(10, y, 254, h, p['tile'], 11)
            color = p['text'] if first else p['muted']
            r.label(25, y + h / 2, str(i + 1), 13 if first else 11.5, color, 'center', True)
            title = spot.name
            if n in r.inferred:
                title = '疑似已开 · ' + title
            r.label(40, y + (20 if first else 16.5), title[:11], 12.5 if first else 11.5, p['text'], bold=first)
            self.area(10, y, 166 if first else 254, h, partial(r.choose, n), radius=14 if first else 11)
            hint = describe(row)
            if first:
                r.label(40, y + 43, hint, 11.5, p['gold'], bold=True)
                action = '完成任务' if n in QUESTS else '标记已收'
                if spot.category == '解谜':
                    action = '机关完成'
                if n in r.plan.grids:
                    action = '电网已关'
                elif n in r.plan.grid_near:
                    action = '宝箱已开'
                self.button(177, y + 11, 77, 40, action, partial(r.confirm, n), 'primary', 12, radius=13)
            else:
                r.label(240, y + 16.5, hint, 10.5, p['dim'], 'e')
                r.label(255, y + 15.5, '›', 14.5, p['muted'], 'e')

    def route(self):
        r = self.r
        p = r.pal
        r.label(291, 21, '路线顺序' if r.plan.enabled else '附近目标', 14.5, p['text'], bold=True)
        self.button(504, 4, 100, 34, '路线设置', self.settings, 'link', 12)
        r.label(291, 64, '点选任意目标，立即设为第一站。', 11.5, p['dim'])
        for i, row in enumerate(r.boxes[:min(12, len(r.plan.route))]):
            d, n, *_ = row
            spot = r.plan.spots[n]
            y = 88 + i * 39
            if not i:
                self.tile(288, y, 316, 35, p['panel'], 11, outline=p['border_hi'],
                          depth_lip=1 if p['mode'] == 'light' else 0)
            else:
                self.tile(288, y, 316, 35, p['tile'], 11)
            r.label(304, y + 17.5, f'{i + 1:02d}', 11, p['gold'] if not i else p['muted'], bold=True)
            r.label(330, y + 17.5, spot.name[:14], 12, p['text'], bold=not i)
            value = '沿街' + distance(r.next_turn()[0]) if i == 0 and r.walk else distance(d)
            r.label(590, y + 17.5, value + '   ›', 11, p['text'] if not i else p['dim'], 'e', not i)
            self.area(288, y, 316, 35, partial(r.choose, n), radius=11)
        if not r.boxes:
            self.tile(316, 232, 260, 128, p['panel'], 16)
            r.label(446, 268, '暂无匹配的目标', 14.5, p['text'], 'center', True)
            self.button(372, 298, 148, 40, '重新选择点位', self.filters, 'primary', 12.5, radius=20)

    def draw_page(self):
        if self.floating:
            self.home()
        elif self.page:
            {'筛选': self.options, '更多': self.more, '记录': self.draw_records,
             '手柄': self.controls_page, '显示': self.display_page}[self.page]()
            self.frame_chrome(self.PAGE_W, self.PAGE_H)
        elif not self.r.live and not self.r.fix and not self.r.book.tab:
            self.locate()
        else:
            return False
        return True
