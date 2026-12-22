import math
import webbrowser
from dataclasses import replace
from functools import partial
from pathlib import Path
from navigation import distance
from quests import KINDS, QUESTS, QIDS, PHASES, Journal, close_enough, position, totals, zones

PAGES = {'附近': '任务列表', '分区': '分区统计', '进度': '主线与声望'}
FILTERS = ('未完成', '可尝试', '全部', '已完成')


class QuestPanel:
    def __init__(self, radar, save: Path):
        self.r = radar
        self.log = Journal(save.with_name('quest_state.json'))
        self.tab = ''
        self.current = self.dismissed = None
        self.goal = None
        self.page = self.filter = self.branch = 0
        self.area = None
        self.kind = '人物'
        self.reveal = False
        self.buttons = []
        self.auto = False
        self.index = []
        self.done = set(radar.done)
        for n, q in QUESTS.items():
            if len(q.get('ranges', [])) > 1:
                self.move_marker(n)

    def move_marker(self, n: int):
        x, y = position(n, self.log.step(n))
        self.r.plan.spots[n] = replace(self.r.plan.spots[n], x=x, y=y)
        self.r.plan.route.clear()

    def blocked(self, done: set[int]) -> set[int]:
        self.done = done
        return {n for n, q in QUESTS.items() if n != self.r.plan.pinned and
                (self.log.missing(n, done) or (self.area is not None and q['area'] != self.area)
                 or (self.filter == 1 and self.log.status(n, done) != '可尝试'))}

    def open(self):
        self.r.under = False
        self.r.entry_fix = None
        self.r.plan.pinned = None
        self.area = None
        self.filter = 0
        self.select_kind('人物')

    def select_kind(self, kind: str):
        self.kind = kind
        self.current = None
        if kind == '流言' and self.filter == 1:
            self.filter = 0
        self.goal = None
        self.r.plan.selected = set(KINDS[:2]) if kind == '人物' else {kind}
        self.r.plan.pinned = None
        self.r.plan.route.clear()
        self.r.under = False
        self.page = 0
        self.switch('附近')

    def switch(self, tab: str):
        self.auto = self.reveal = False
        self.tab = tab
        if tab == '任务卡' and self.current is None:
            rows = self.list_rows()
            if not rows:
                self.tab = '附近'
                return
            self.show(rows[0][2])

    def close(self):
        n = self.r.atlas.target
        near = n in QUESTS and self.r.fix and close_enough(n, self.r.fix, self.log.step(n))
        self.dismissed = n if near else None
        if self.auto and self.current == self.tracked():
            self.dismissed = self.current
        self.tab = ''
        self.auto = False
        self.r.atlas.expanded = False

    def follow(self):
        self.close()
        self.dismissed = None
        self.r.plan.pinned = None
        self.r.plan.route.clear()
        self.r.under = False

    def show(self, n: int, auto: bool = False):
        self.current = n
        self.branch = 0
        self.auto = auto
        self.reveal = False
        self.tab = '任务卡'

    def tracked(self) -> int | None:
        r = self.r
        n = r.tracker.current
        if r.live and n in QUESTS and n not in r.done and QUESTS[n]['kind'] in r.plan.selected:
            return n
        return None

    def track(self):
        r = self.r
        if r.live and r.play.hwnd and r.play.mode == '完整面板':
            n = self.tracked() if r.hud else None
            if self.auto and self.current != n and (n or QUESTS[self.current]['kind'] in KINDS[:2]):
                self.tab, self.auto = '', False
            if n:
                if self.dismissed != n:
                    self.dismissed = None
                    if not (r.panel or r.compact or self.tab):
                        self.show(n, True)
                return
            if r.atlas.target in QUESTS and QUESTS[r.atlas.target]['kind'] in KINDS[:2]:
                return
        n = r.atlas.target
        if n != self.dismissed or (n in QUESTS and r.fix.score >= .5 and
                                    not close_enough(n, r.fix, self.log.step(n))):
            self.dismissed = None
        if self.auto and self.current != n:
            self.tab = ''
            self.auto = False
        if n not in QUESTS or r.panel or r.compact or self.tab or n == self.dismissed:
            return
        if close_enough(n, r.fix, self.log.step(n)):
            self.show(n, True)

    def navigate(self, n: int):
        if self.goal and n != self.goal and QUESTS[n]['id'] not in QUESTS[self.goal].get('needs', []):
            self.goal = None
        self.r.under = False
        self.r.choose(n)
        self.show(n)
        self.dismissed = None

    def prerequisite(self, n: int):
        if not self.goal or QUESTS[self.current]['id'] not in QUESTS[self.goal].get('needs', []):
            self.goal = self.current
        self.navigate(n)

    def mark(self, n: int):
        if n in self.r.done:
            self.r.restore(n)
            self.show(n)
        else:
            self.r.confirm(n)

    def complete(self, n: int):
        branch = self.branch if n == self.current else 0
        self.done = set(self.r.done)
        self.show(n)
        self.r.plan.pinned = None
        self.r.plan.route.clear()
        if self.goal and self.goal not in self.done and QUESTS[n]['id'] in QUESTS[self.goal].get('needs', []):
            remaining = [QIDS[k] for k in QUESTS[self.goal]['needs'] if QIDS[k] not in self.done]
            self.navigate(remaining[0] if remaining else self.goal)
            return
        self.goal = None
        follow = self.log.following(n, self.done, self.r.fix)
        if follow:
            chosen = follow[branch % len(follow)]
            if not self.log.missing(chosen, self.done):
                self.r.choose(chosen)

    def button(self, x, y, w, h, label, fn, active=False, color=None, size=11, radius=10):
        style = 'on' if active else ''
        if label in ('地图指引', '附近指引') or label == '标记完成' and self.r.plan.pinned == self.current:
            style = 'primary'
        if '↗' in label:
            style = 'quiet'
        if label == '×':
            style = 'circle'
        self.r.ui.button(x, y, w, h, label, fn, style, size, radius=radius)

    def line(self, x, y, value, width=27, color=None, size=11):
        if color is None:
            color = self.r.pal['dim']
        for i in range(0, len(value), width):
            self.r.label(x, y, value[i:i + width], size, color)
            y += 17
        return y

    def draw(self):
        r = self.r
        p = r.pal
        self.buttons = []
        if self.tab == '任务卡':
            self.button(285, 5, 104, 32, '‹  返回列表', partial(self.switch, '附近'), size=12, radius=16)
        else:
            r.label(290, 21, '街区任务簿', 14.5, p['text'], bold=True)
        r.label(566, 21, f'已记 {len(self.done & QUESTS.keys())} / {len(QUESTS)}', 10.5, p['dim'], 'e', True)
        r.ui.button(581, 7, 28, 28, '×', self.close, 'circle', 16, radius=14)
        if self.tab != '任务卡':
            r.ui.tile(283, 46, 326, 35, p['slot'], 17, tags='track')
            for i, (key, name) in enumerate(PAGES.items()):
                r.ui.button(286 + i * 108, 48, 104, 31, name, partial(self.switch, key),
                            'on' if self.tab == key else 'quiet', 12, radius=15, tab=True)
        {'附近': self.list_page, '任务卡': self.card, '分区': self.regions, '进度': self.settings}[self.tab]()
        r.label(446, 575, 'Gucia Library  ·  SilverPalace.life  ·  白银之城 Wiki', 9.5, p['muted'], 'center')

    def change_filter(self):
        self.filter = (self.filter + 1) % len(FILTERS)
        if self.kind == '流言' and self.filter == 1:
            self.filter = 2
        self.page = 0

    def region(self, area):
        self.area = area
        self.current = self.goal = None
        self.r.plan.route.clear()
        self.r.plan.pinned = None
        self.page = 0
        self.filter = 0
        self.switch('附近')

    def list_page(self):
        r = self.r
        p = r.pal
        for i, k in enumerate(('人物', *KINDS)):
            label = '差事与轶闻' if k == '人物' else k
            active = self.kind == k
            r.label(326 + i * 81, 100, label, 12, p['text'] if active else p['dim'], 'center', active)
            if active:
                r.ui.tile(306 + i * 81, 113, 40, 2.5, p['accent'], 2, outline=None)
            self.buttons.append((286 + i * 81, 84, 77, 34, partial(self.select_kind, k)))
        name = '全城' if self.area is None else r.areas[self.area] + ' ×'
        self.button(286, 121, 92, 26, name, partial(self.region, None) if self.area is not None else partial(self.switch, '分区'), radius=13)
        self.button(383, 121, 83, 26, FILTERS[self.filter] + ' ›', self.change_filter, radius=13)
        rows = self.list_rows()
        pages = max(1, math.ceil(len(rows) / 7))
        self.page = min(self.page, pages - 1)
        self.index = rows[self.page * 7:self.page * 7 + 7]
        r.label(514, 134, f'{len(rows)} 项', 10.5, p['muted'], 'e')
        if self.filter == 3:
            self.button(521, 121, 85, 26, '看未完成', self.change_filter, True, radius=13)
        else:
            self.button(521, 121, 85, 26, '附近指引', self.follow, True, radius=13)
        for i, (_, _, n, status) in enumerate(self.index):
            self.list_row(i, n, status)
        if not rows:
            r.ui.tile(316, 276, 260, 72, p['panel'], 16)
            r.label(446, 312, '这里没有符合条件的任务', 12, p['dim'], 'center')
        self.button(286, 506, 78, 29, '‹ 上一页', partial(setattr, self, 'page', (self.page - 1) % pages), radius=14)
        r.label(446, 520, f'{self.page + 1} / {pages}', 11, p['dim'], 'center')
        self.button(528, 506, 78, 29, '下一页 ›', partial(setattr, self, 'page', (self.page + 1) % pages), radius=14)
        r.label(446, 553, '点任务看攻略  ·  附近指引会在靠近时展开任务卡', 10, p['muted'], 'center')

    def list_rows(self):
        fix = self.r.fix
        rows = []
        for n, q in QUESTS.items():
            if self.area is not None and self.area != q['area']:
                continue
            if q['kind'] not in (KINDS[:2] if self.kind == '人物' else (self.kind,)):
                continue
            status = self.log.status(n, self.done)
            if self.filter == 0 and n in self.done:
                continue
            if self.filter in (1, 3) and status != FILTERS[self.filter]:
                continue
            x, y = position(n, self.log.step(n))
            dist = math.hypot(fix.x - x, fix.y - y) if fix else q['area']
            rows.append((dist, q['id'], n, status))
        return sorted(rows)

    def list_row(self, i, n, status):
        r = self.r
        p = r.pal
        q = QUESTS[n]
        y = 155 + 49 * i
        dot_col = p['gold'] if status == '缺前置' else p['muted'] if status == '待核对' else p['mint']
        r.ui.tile(286, y, 320, 45, p['panel'], 13)
        r.cv.create_oval(*map(r.p, (295, y + 19.5, 300, y + 24.5)), fill=dot_col, outline='')
        r.label(308, y + 15, q['title'][:16], 12.5, p['text'], bold=True)
        r.label(308, y + 33, f"{r.areas[q['area']]}  ·  {q['kind']}", 10.5, p['dim'])
        r.label(576, y + 15 if r.fix else y + 22.5, status, 10.5, dot_col, 'e', status != '待核对')
        r.label(597, y + 22, '›', 15, p['muted'], 'e')
        if r.fix:
            r.label(576, y + 33, distance(self.index[i][0]), 10, p['dim'], 'e')
        self.buttons.append((286, y, 320, 45, partial(self.show, n)))

    def regions(self):
        r = self.r
        p = r.pal
        rows = totals(self.done)
        r.label(291, 100, '各区剩余', 12.5, p['text'], bold=True)
        for j, k in enumerate(KINDS):
            r.label(432 + 72 * j, 100, k, 11, p['dim'], 'center', True)
        r.ui.tile(285, 114, 322, 376, p['panel'], 16)
        for i, counts in enumerate(rows):
            y = 116 + i * 31
            if i % 2 == 1:
                r.rect(287, y, 318, 30, p['row_alt'])
            r.label(298, y + 15, r.areas[i], 11, p['text'])
            self.buttons.append((286, y, 110, 29, partial(self.region, i)))
            for j, count in enumerate(counts):
                r.label(432 + j * 72, y + 15, str(count), 12, p['text'] if count else p['muted'], 'center', bool(count))
                self.buttons.append((396 + j * 72, y, 70, 29, partial(self.region_kind, i, j)))
        r.ui.tile(285, 496, 322, 32, p['tile'], 12)
        r.label(298, 512, '全城剩余', 12, p['text'], bold=True)
        for j, col in enumerate(zip(*rows)):
            r.label(432 + 72 * j, 512, str(sum(col)), 12.5, p['text'], 'center', True)
        r.label(446, 548, '点数字查看该区该类  ·  每条流言单独计数', 10.5, p['muted'], 'center')

    def region_kind(self, area: int, kind: int):
        self.region(area)
        self.select_kind(KINDS[kind])

    def update(self, key, value):
        setattr(self.log, key, value)
        self.log.save()
        self.r.plan.route.clear()

    def settings(self):
        r = self.r
        p = r.pal
        r.label(290, 103, '主线进度', 13, p['text'], bold=True)
        r.label(290, 126, '选已达到的最近一个节点，不确定可留空。', 10.5, p['dim'])
        for i, label in enumerate(('未填写', *PHASES)):
            self.button(286 + i % 2 * 162, 147 + i // 2 * 35, 157, 30, label,
                        partial(self.update, 'phase', i - 1), self.log.phase == i - 1, radius=11)
        r.label(290, 311, '声望等级', 12.5, p['text'], bold=True)
        r.ui.tile(283, 327, 326, 36, p['slot'], 18)
        for i, (value, label) in enumerate([(-1, '未填写'), (0, '低于16'), (16, '16 至 29'), (30, '30 及以上')]):
            r.ui.button(286 + i * 81, 330, 77, 30, label, partial(self.update, 'rep', value),
                        'on' if self.log.rep == value else 'quiet', 11, radius=15)
        self.button(286, 382, 320, 34, ('已到' if self.log.revival else '未确认') + ' · 死体苏生之谜已到揭露真相阶段',
                    partial(self.update, 'revival', not self.log.revival), self.log.revival, radius=12)
        r.ui.tile(286, 434, 320, 114, p['panel'], 14)
        self.line(298, 452, '已填写的条件和任务完成标记用于推荐路线。前置未满足的任务留在清单，方便查看缺什么。', 26)
        self.line(298, 504, '“可尝试”只表示已记录的条件符合。位置、楼层和剧情触发请以游戏内提示为准。', 26)

    def goto_step(self, n: int, step: int):
        self.log.steps[QUESTS[n]['id']] = step
        self.log.save()
        self.move_marker(n)
        if n not in self.done:
            self.navigate(n)

    def card(self):
        r = self.r
        p = r.pal
        n = self.current
        q = QUESTS[n]
        title = q['title']
        status = '追踪中' if n == self.tracked() else self.log.status(n, self.done)
        r.label(289, 73, title[:15], 16, p['text'], bold=True)
        st_col = p['gold'] if status in ('缺前置', '待核对') else p['mint']
        r.ui.tile(548, 62, 58, 22, p['tile'], 11)
        r.label(577, 73, status, 10.5, st_col, 'center', True)
        r.label(290, 103, f"{r.areas[q['area']]}  ·  {q['kind']}  ·  {q['id']}", 11.5, p['dim'])
        r.ui.divider(289, 124, 315)
        if 'bounds' in q:
            self.rumor(n, q)
        else:
            self.mission(n, q)
        self.recommend(n, q)
        if n not in self.done:
            label = '跟踪中' if r.plan.pinned == n and r.fix else '地图指引'
            self.button(286, 489, 154, 38, label, partial(self.navigate, n), True, size=13, radius=19)
        else:
            self.button(286, 490, 154, 36, '回任务清单', partial(self.switch, '附近'), radius=18)
        self.button(447, 489, 159, 38, '撤销完成' if n in self.done else '标记完成',
                    partial(self.mark, n), size=13, radius=19)
        self.sources(q)

    def mission(self, n, q):
        r = self.r
        p = r.pal
        r.label(289, 148, '接取  ' + q['role'], 12, p['text'], bold=True)
        r.label(289, 172, q['gate'] + (f"  ·  声望 {q['rep']}+" if q['rep'] else ''), 11, p['dim'])
        self.line(289, 194, q['story'], 28)
        missing = self.log.missing(n, self.done)
        if n in self.done:
            info = '完成记录已保存，可在下方单独撤销。'
        elif missing:
            info = '未记  ' + '、'.join(missing)
        elif q['needs']:
            info = '已记前置  ' + '、'.join(QUESTS[QIDS[k]]['title'] for k in q['needs'])
        else:
            info = '点「主线与声望」填写进度，地点仅供参考。'
        self.line(289, 230, info, 28, p['gold'])
        steps = q['steps']
        tracked = self.tracked() == n
        live_step = r.tracker.step if r.live and r.tracker.current == n else None
        heading = '任务步骤' if live_step is None else f'画面识别 · 第 {live_step + 1} 步'
        r.label(289, 267, heading if not self.reveal else '解题提示', 13, p['text'], bold=True)
        if 'answer' in q:
            self.button(508, 254, 98, 25, '收起答案' if self.reveal else '查看答案',
                        partial(setattr, self, 'reveal', not self.reveal), self.reveal, radius=12)
        r.ui.tile(286, 284, 320, 121, p['panel'], 14)
        if self.reveal:
            self.line(298, 304, q['answer'], 24, p['text'], 12)
        else:
            step = live_step if tracked or live_step is not None else self.log.step(n)
            for i, item in enumerate(steps):
                y = 287 + i * 23
                if step == i:
                    r.ui.tile(290, y, 312, 22, p['tile'], 7)
                r.label(299, y + 11, f'{i + 1}', 11, p['text'] if step == i else p['muted'], bold=True)
                r.label(315, y + 11, item if len(item) <= 23 else item[:22] + '…', 11.5,
                        p['text'] if step == i else p['dim'], bold=step == i)
                self.buttons.append((287, y, 318, 22, partial(self.goto_step, n, i)))
        hint = q.get('caution', '点步骤记录进度。地图只指接取参考点。')
        if q['id'] == 'EA0502':
            hint = '点步骤可按顺序切换四个呼救范围。'
        if tracked and live_step is None:
            hint = '已识别任务名，尚未识别具体步骤。'
        if live_step is not None:
            hint = ('下一步  ' + steps[live_step + 1] if live_step + 1 < len(steps)
                    else '最后一步。等游戏提示完成，也可手动确认。')
        self.line(289, 415, hint, 30, p['dim'], 10)

    def rumor(self, n, q):
        r = self.r
        p = r.pal
        (a, b), (c, d) = q['bounds']
        r.label(290, 158, '查找范围  ·  虚线框', 13, p['text'], bold=True)
        r.label(290, 186, f'约 {round(abs(a - c) * .75)} × {round(abs(b - d) * .75)} 米', 12, p['dim'])
        self.line(290, 217, q['clue'], 24, p['text'], 12)
        self.line(290, 253, '虚线框只表示平面范围，楼层以现场为准。')
        nearby = [v for k, v in QUESTS.items() if k != n and v.get('bounds') == q['bounds']]
        r.label(290, 294, f'同一范围还有 {len(nearby)} 条', 12, p['text'], bold=True)
        for i, v in enumerate(nearby[:4]):
            k = QIDS[v['id']]
            self.button(287, 314 + i * 29, 318, 26, ('已记  ' if k in self.done else '') + v['title'][:22],
                        partial(self.show, k), k in self.done, radius=10)
        if len(nearby) > 4:
            r.label(290, 441, '其余条目可在分区中查看', 10, p['muted'])

    def recommend(self, n, q):
        r = self.r
        p = r.pal
        needs = [QIDS[k] for k in q.get('needs', []) if QIDS[k] not in self.done]
        if needs and n not in self.done:
            self.button(286, 451, 320, 29, '先查  ›  ' + QUESTS[needs[0]]['title'], partial(self.prerequisite, needs[0]), True, radius=14)
            return
        if self.goal and self.goal != n and QUESTS[n]['id'] in QUESTS[self.goal].get('needs', []):
            r.label(446, 465, '完成后继续  ·  ' + QUESTS[self.goal]['title'], 11, p['mint'], 'center')
            return
        follow = self.log.following(n, self.done, r.fix)
        if not follow:
            msg = '暂无未完成的关联项' if r.fix else '选地图指引后，在左侧地图点选起点'
            r.label(446, 465, msg, 11, p['dim'], 'center')
            return
        idx = self.branch % len(follow)
        key = follow[idx]
        title = ('同区' if 'bounds' in q else '后续') + '  ›  ' + QUESTS[key]['title'][:14]
        self.button(286, 451, 240, 29, title, partial(self.navigate, key), True, radius=14)
        self.button(530, 451, 76, 29, f'{idx + 1}/{len(follow)}  ›', partial(setattr, self, 'branch', idx + 1), radius=14)

    def sources(self, q):
        urls = [('Gucia 地图', 'https://gucia-library.pages.dev/?open=' + q['id'])]
        if 'number' in q:
            urls.append(('流程来源', 'https://silverpalace.life/zh-hans/database/quests/#quest-' + q['number']))
            number = '31112' if q['id'] == 'EF0001' and self.log.step(self.current) > 0 else q['number']
            urls.append(('推理原页', q['case']) if 'case' in q else
                        ('任务 Wiki', 'https://sp.csxylic.com/commissions/' + number + '/'))
        for i, (name, url) in enumerate(urls):
            self.button(286 + i * 108, 533, 104, 26, name + ' ↗', partial(webbrowser.open, url), size=10, radius=10)

    def outline(self, view):
        r = self.r
        n = r.atlas.target
        if n not in QUESTS:
            return
        points = zones(n, self.log.step(n))
        if not points:
            return
        a = math.radians(r.fix.angle)
        c, s = math.cos(a), math.sin(a)
        coords = []
        for x, y in points:
            dx, dy = x - r.fix.x, y - r.fix.y
            pos = view.project(dx * c - dy * s, dx * s + dy * c)
            if pos is None:
                return
            coords.extend(map(r.p, pos))
        r.cv.create_polygon(*coords, fill='', outline='#f4f4f5', dash=(5, 3), width=max(1, r.p(1.6)))
