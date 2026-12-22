import sys
import time
from pathlib import Path
sys.dont_write_bytecode = True

try:
    from capture import capture, game, game_window, gui, task_regions, hud_bounds, screenshot_maps
except ImportError as exc:
    if __name__ == '__main__':
        from tkinter import messagebox
        messagebox.showerror('寻宝雷达 · 缺少依赖', f'{exc}\n请在项目根目录执行\npython -m pip install -r requirements.txt')
    raise

from locator import ROOT, BASE, LIBRARY, Locator, Fix, nearby


def wait_for_desktop():
    # Windows 上 Tk 首次显示可能激活面板。只在启动时等游戏切到后台。
    while game():
        time.sleep(.25)


if __name__ == '__main__' and BASE == LIBRARY:
    from library_import import ready
    if '--import-library' in sys.argv or not ready(BASE):
        from library_setup import prepare
        wait_for_desktop()
        source = Path(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == '--import-library' else None
        if not prepare(BASE, source):
            sys.exit()
    (ROOT / 'library-user').mkdir(exist_ok=True)

from task_reader import Reader
from task_tracker import Tracker
import tkinter as tk
import win32con as wc
from tkinter import messagebox, filedialog
from functools import cached_property
import json
import math
from PIL import Image, ImageTk, ImageEnhance
from streets import Streets
from roads import Roads, Point, length_of
from observations import Observer, HAS_TEMPLATES
from navigation import View, distance, badge, live_layout, district
from explore import Planner
from desk import Desk
from docking import place, snap
from motion import PageMotion
from guide import Guide, ease
from gamepad import Controls
from play import Play
from atlas_data import INFO, FLOORS, offset, relative, load_progress, export_progress
from atlas_panel import Atlas
from quests import QUESTS, QIDS, zones
from quest_panel import QuestPanel
from theme import palette, TkAssetCache, round_image

STATE = ROOT / 'library-user' if BASE == LIBRARY else ROOT
SAVE = STATE / 'progress.json'
AUTO = STATE / 'inferred.json'


def direction(dx: float, dy: float) -> str:
    if math.hypot(dx, dy) < 2:
        return '此处'
    i = round(math.atan2(dx, -dy) * 4 / math.pi) % 8
    return ('上', '右上', '右', '右下', '下', '左下', '左', '左上')[i]


class Radar:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.scale = min(2.0, (root.winfo_screenheight()-102)/588, (root.winfo_screenwidth()-45)/618,
                         max(1.1,root.winfo_screenheight()/830))
        self.manual_scale = self.scale
        self.frame_rect = None
        self.perspective = True
        data = json.loads((BASE / 'chests.json').read_text('utf8'))
        self.points, self.areas = data['points'], data['districts']
        self.plan = Planner(self.points)
        self.guide = Guide(self)
        self.live = False
        self.tick_job = None
        self.atlas = Atlas(self)
        self.entry_fix = None
        self.view = None
        self.boxes = []
        self.walk: list[Point] = []
        self.hud = True
        self.overview = False
        self.pad = Controls(SAVE.with_name('controls.json'))
        self.play = Play(self)
        self.assets = TkAssetCache()
        self.ui = Desk(self)
        self.password = ''
        self.done = json.loads(SAVE.read_text('utf8')) if SAVE.exists() else []
        self.extra_path = SAVE.with_name('gucia_extra.json')
        self.extra = set(json.loads(self.extra_path.read_text('utf8'))) if self.extra_path.exists() else set()
        # 旧版把这些任务存在网站独有点位中。读取时合并，第一次变更时再保存。
        legacy = self.extra & QIDS.keys()
        self.done.extend(QIDS[k] for k in sorted(legacy) if QIDS[k] not in self.done)
        self.extra -= legacy
        self.legacy_quests = bool(legacy)
        self.book = QuestPanel(self,SAVE)
        self.inferred = json.loads(AUTO.read_text('utf8')) if AUTO.exists() else []
        self.keep_path = SAVE.with_name('keep_visible.json')
        self.keep = set(json.loads(self.keep_path.read_text('utf8'))) if self.keep_path.exists() else set()
        self.inferred = [n for n in self.inferred if n not in self.keep and n not in self.done]
        self.history_path = SAVE.with_name('auto_records.json')
        self.history = json.loads(self.history_path.read_text('utf8')) if self.history_path.exists() else []
        self.history = [row for row in self.history if row[0] in self.done or row[0] in self.inferred]
        self.reader = None
        self.reader_until = 0.
        self.tracker = Tracker(self.plan.spots)
        self.next_scan = 0.
        self.scan_session = 0
        self.last_frame = None
        self.frame_time = 0.
        root.bind('<Destroy>',self.on_destroy,add='+')
        self.filtering = True
        self.compact = self.under = False
        self.fix = self.last_drawn = self.anchor = None
        self.status = '手动地图'
        self.reward_until = 0.0
        self.notice = ''
        self.slide_job = None
        self.origin = root.winfo_screenwidth()//2,max(24,self.p(28))
        self.closing = self.minimized = False
        root.protocol('WM_DELETE_WINDOW',self.request_close)
        root.title('白银之城 · 寻宝雷达')
        root.overrideredirect(True)
        root.attributes('-transparentcolor',Desk.KEY)
        root.resizable(False,False)
        self.cv = tk.Canvas(root, bg=Desk.KEY, bd=0, highlightthickness=0)
        self.cv.pack()
        self.motion = PageMotion(self)
        self.cv.bind('<Button-1>',self.press)
        self.cv.bind('<B1-Motion>',self.drag)
        self.cv.bind('<ButtonRelease-1>',self.drop)
        root.bind('<Map>',self.on_map,add='+')
        self.cv.bind('<Motion>',self.ui.point)
        self.cv.bind('<Leave>',lambda _:self.ui.point())
        root.bind('<Escape>',self.escape)
        self.render()

    @cached_property
    def city(self) -> Image.Image:
        with Image.open(BASE/'city.png') as image:
            return image.convert('RGB')

    @cached_property
    def streets(self) -> Streets:
        return Streets(self.city)

    @cached_property
    def roads(self) -> Roads:
        return Roads()

    @cached_property
    def locator(self) -> Locator:
        return Locator(self.city)

    @cached_property
    def observer(self) -> Observer:
        return Observer(self.city,self.points)

    def request_close(self):
        if self.closing:
            return
        self.closing = True
        if messagebox.askyesno('退出寻宝雷达','确定退出寻宝雷达吗？\n退出后会停止识别，已记录的进度会保留。',
                               parent=self.root,default='no'):
            self.root.destroy()
        else:
            self.closing = False

    def minimize(self):
        self.minimized = True
        self.guide.hide()
        self.play.peek = self.play.approach = None
        gui.ShowWindow(self.play.panel(),wc.SW_MINIMIZE)

    @property
    def pal(self) -> dict:
        return palette(self.pad.theme)

    def set_theme(self, mode: str):
        if mode not in ('light', 'dark') or self.pad.theme == mode:
            return
        self.pad.theme = mode
        self.pad.save()
        self.assets.clear()
        self.ui.map_image = None
        self.ui.hud_preview = None
        self.last_drawn = None

    def toggle_option(self,option:str):
        setattr(self.pad,option,not getattr(self.pad,option))
        if option=='chests':
            self.__dict__.pop('observer',None)
            self.reset_scan()
            self.last_frame = None
            self.plan.route.clear()
            self.play.peek = self.play.approach = None
        self.pad.save()
        self.last_drawn = None

    def escape(self,_):
        if self.ui.floating and not self.ui.expanded:
            self.request_close()
            return
        self.ui.back()
        self.render(navigate=True)
        if not self.play.hwnd:
            self.ui.select_first()

    @property
    def panel(self):
        return bool(self.ui.page)

    def p(self, n: float) -> int:
        return round(n * self.scale)

    def resize(self):
        if not self.play.hwnd:
            self.scale = self.manual_scale
        bar = self.ui.floating
        if not bar and self.slide_job is not None:
            self.root.after_cancel(self.slide_job)
            self.slide_job = None
        if bar:
            width = self.p(Desk.WIDTH)
            height = self.p(Desk.OPEN if self.ui.expanded else Desk.BAR)
            if self.slide_job is not None:
                height = self.slide_height
        else:
            wide = not self.live or self.ui.page or self.book.tab or self.atlas.expanded
            width = self.p(618 if wide and not self.compact else 274)
            height = self.p(42 if self.compact else 588)
        self.cv.config(width=width,height=height,bg=Desk.KEY)
        if not self.play.hwnd:
            self.position(width,height)

    def position(self,width:int,height:int):
        sw,sh = self.root.winfo_screenwidth(),self.root.winfo_screenheight()
        cx,top = self.origin
        if self.ui.floating and not self.anchor:
            x,top = place((0,0,sw,sh),(width,height),self.pad.position)
            cx = x+width//2
            self.origin = cx,top
        x = max(0,min(cx-width//2,sw-width))
        y = max(0,min(top,sh-height-52))
        self.root.geometry(f'+{x}+{y}')

    def slide(self,from_game:bool=False):
        if self.slide_job is not None:
            self.root.after_cancel(self.slide_job)
        self.scale = self.manual_scale
        start = self.p(Desk.BAR) if from_game else int(self.cv['height'])
        end = self.p(Desk.OPEN if self.ui.expanded else Desk.BAR)
        self.slide_height = start
        duration = (.185 if self.ui.expanded else .155)*max(.35,(abs(end-start)/self.p(Desk.OPEN-Desk.BAR))**.5)
        since = None

        def step():
            nonlocal since
            now = time.perf_counter()
            # 首次绘制中文和图标可能耗时，别把它算成已播完的动画。
            if since is None:
                since = now - .008
            if self.play.hwnd or not self.ui.floating:
                self.slide_job = None
                return
            t = min(1.,(now-since)/duration)
            height = round(start+(end-start)*ease(t))
            if t>=1:
                self.slide_job = None
            if height!=self.slide_height:
                self.cv.move('slide_edge', 0, height-self.slide_height)
                self.slide_height = height
                self.cv.config(height=height)
                self.position(self.p(Desk.WIDTH),height)
            if t<1:
                delay = max(1,round(10-1000*(time.perf_counter()-now)))
                self.slide_job = self.root.after(delay,step)
            elif self.ui.expanded:
                self.cv.delete('slide_edge')
            else:
                self.render()

        self.slide_job = self.root.after(8,step)

    def rect(self, x, y, w, h, color):
        self.cv.create_rectangle(*map(self.p, (x,y,x+w,y+h)), fill=color, outline='')

    def label(self, x, y, text, size=12, color=None, anchor='w', bold=False):
        if color is None:
            color = self.pal['text']
        self.cv.create_text(self.p(x), self.p(y), text=text, anchor=anchor, fill=color,
                            font=('Microsoft YaHei UI', -self.p(size), 'bold' if bold else 'normal'))

    def press(self,e):
        x,y = self.motion.local(e.x,e.y)
        self.anchor = None
        # Windows 有时先激活窗口，再把同一次点击送到刚展开的菜单上。
        if self.play.pending_game:
            self.play.accept_pending()
            return
        if self.play.target and self.slide_job is not None and y<Desk.BAR:
            return
        self.cv.focus_set()
        hit = self.ui.hit(x,y)
        if hit:
            self.ui.selection = None
            fn = hit[4]
            if hit[5]=='crosshair':
                fn(x,y)
            else:
                fn()
        elif y<(64 if self.ui.floating else 42):
            self.anchor = (e.x,e.y)
            self.moved = False
            return
        else:
            return
        if not self.closing:
            self.render(navigate=True)

    def confirm(self, num: int, source:str=''):
        if num in self.done:
            return
        if num in self.tracker.chests:
            self.tracker.chest = None
            if 'observer' in vars(self) and num in self.observer.candidates:
                self.observer.pending = self.observer.active = None
        self.save(self.done+[num],source=source)
        if num==self.tracker.current:
            self.tracker.current = self.tracker.step = None
        if num in self.plan.grids or num in self.plan.rewards:
            box = self.plan.rewards.get(num)
            self.notice = '电网已记' if num in self.plan.grids else '机关已记'
            self.reward_until = time.monotonic()+3
            self.plan.route.clear()
            if (not self.live or self.pad.chests) and box and box not in self.done and box not in self.inferred and box not in self.plan.skipped:
                if not source or (not self.panel and not self.book.tab and self.plan.pinned in (None,num,box)):
                    self.choose(box)
                    self.notice = '已指向附近精工箱'
            return
        self.atlas.reference = num if 'z' in INFO.get(num,{}) else None
        focused = self.book.tab=='任务卡' and self.book.current==num
        if source and focused and self.book.auto and num!=self.plan.pinned:
            self.book.close()
            return
        if num in QUESTS and (not source or focused or self.plan.pinned==num):
            self.book.complete(num)

    def choose(self, num: int):
        if num in QUESTS:
            self.book.show(num)
        else:
            self.book.close()
        self.plan.selected.add(self.plan.spots[num].category)
        self.plan.skipped.discard(num)
        self.plan.pinned = num
        self.plan.route.clear()
        self.atlas.blocked = None
        self.atlas.expanded = True

    def pick(self, x: float, y: float):
        if self.fix and self.view:
            v = self.view
            dy = (y-190)/v.tilt
            scale = v.zoom * (1+v.slope*dy)
            dx,dy = (x-137)/scale,dy/scale
            c,s = math.cos(math.radians(self.fix.angle)), math.sin(math.radians(self.fix.angle))
            u,w = self.fix.x+dx*c+dy*s,self.fix.y-dx*s+dy*c
        else:
            if not 99<=y<=269:
                return
            u,w = (x-10)*3072/254,(y-99)*2048/170
        self.manual(Fix(round(u),round(w),0,1.0))

    def manual(self, fix: Fix | None):
        if self.live:
            self.play.stop()
            self.stop_reader()
            self.scale = self.manual_scale
            self.frame_rect = None
        self.live = False
        self.last_frame = None
        if 'locator' in vars(self):
            self.locator.last = self.locator.candidate = None
        if self.tick_job is not None:
            self.root.after_cancel(self.tick_job)
            self.tick_job = None
        self.guide.close()
        self.root.attributes('-topmost',False)
        self.fix,self.entry_fix = fix,None
        self.status = '手动地图'
        self.plan.route.clear()
        if self.plan.pinned not in QUESTS:
            self.plan.pinned = None
        self.atlas.reference = None
        if 'observer' in vars(self):
            self.observer.pending = self.observer.active = None
            self.observer.empty.clear()
            self.observer.group_clear.clear()
            self.observer.group_origin = None
            self.observer.group_blocked = False
        self.reward_until = 0.0
        self.last_drawn = None

    def live_toggle(self):
        if self.live:
            self.manual(None)
            return
        if not messagebox.askyesno('实时模式有封号风险',
                '国服公平运营声明禁止第三方辅助工具。实时识图可能导致封号。\n\n'
                '开启后会在本机读取前台游戏的小地图、交互、任务栏、完成提示和奖励区域，'
                '自动记录匹配到的完成提示。可在设置里找回。不会保存截图。\n\n仍要开启吗？',
                default='no',parent=self.root):
            return
        self.start_live()

    def start_live(self):
        self.manual(None)
        self.live = True
        self.ui.return_bar()
        self.ui.expanded = False
        self.root.attributes('-topmost',True)
        self.play.allow_return()
        self.play.poll_start()
        self.tick()

    def dock(self, x:int, y:int, w:int, h:int):
        if self.frame_rect == (x,y,w,h) and self.play.hwnd:
            return
        self.frame_rect = x,y,w,h
        self.scale,left,top = live_layout(w,h)
        if self.play.mode=='完整面板':
            self.root.geometry(f'+{x+left}+{y+top}')
        self.last_drawn = None

    def from_image(self):
        filename = filedialog.askopenfilename(parent=self.root,title='选择街道截图或完整小地图',
            filetypes=[('图片','*.png *.jpg *.jpeg *.webp *.bmp')])
        if not filename:
            return
        try:
            with Image.open(filename) as im:
                for patch in screenshot_maps(im):
                    self.locator.last = None
                    fix = self.locator.locate(patch)
                    if fix:
                        break
            if not fix:
                raise ValueError('请使用完整街道截图，或只裁出带罗盘的正方形小地图。')
            self.manual(fix)
            self.status = '截图定位'
        except (OSError,ValueError) as exc:
            messagebox.showwarning('截图无法定位',str(exc),parent=self.root)

    def transfer(self, importing:bool):
        try:
            options = dict(parent=self.root,filetypes=[('Gucia 进度','*.json')])
            if importing:
                name = filedialog.askopenfilename(**options,title='导入 Gucia 已收集点位')
                if not name:
                    return
                nums,extra,ignored = load_progress(Path(name))
                new = [n for n in nums if n not in self.done]
                kept = extra-self.extra
                summary = (f'可新增 {len(new)} 项，另保留 {len(kept)} 个网站独有点位供导出。'
                           f'跳过 {ignored} 个未知编号。不会清除已有记录。')
                if not new and not kept:
                    messagebox.showinfo('进度相同',summary,parent=self.root)
                elif messagebox.askyesno('合并已收集点位',summary,parent=self.root):
                    if kept:
                        if self.legacy_quests:
                            self.save(self.done)
                        tmp = self.extra_path.with_suffix('.tmp')
                        tmp.write_text(json.dumps(sorted(self.extra|kept)),'utf8')
                        tmp.replace(self.extra_path)
                        self.extra.update(kept)
                    if new:
                        self.save(self.done+new)
                    self.plan.route.clear()
            else:
                name = filedialog.asksaveasfilename(**options,title='只导出已确认点位，请另存为新文件',
                    defaultextension='.json',initialfile=time.strftime('Gucia_%Y%m%d_%H%M%S.json'))
                if name:
                    total = export_progress(Path(name),self.done,self.extra)
                    messagebox.showinfo('导出完成',f'已导出 {total} 项，包含 {len(self.extra)} 个网站独有点位。',parent=self.root)
        except FileExistsError:
            messagebox.showwarning('未覆盖文件','请选择新的文件名。',parent=self.root)
        except (OSError,ValueError) as exc:
            messagebox.showwarning('进度操作失败',str(exc),parent=self.root)

    def save(self, items: list[int], inferred=False, source:str=''):
        old = self.inferred if inferred else self.done
        changed = set(old)^set(items)
        path = AUTO if inferred else SAVE
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(items), 'utf8')
        tmp.replace(path)
        if inferred:
            self.inferred = items
        else:
            self.done = items
            if self.legacy_quests:
                tmp = self.extra_path.with_suffix('.tmp')
                tmp.write_text(json.dumps(sorted(self.extra)),'utf8')
                tmp.replace(self.extra_path)
                self.legacy_quests = False
            if set(items).intersection(self.inferred):
                self.save([i for i in self.inferred if i not in items], True)
        history = [row for row in self.history if row[0] not in changed]
        if source:
            history.extend([n,source,time.strftime('%m-%d %H:%M')] for n in items if n in changed)
        if history!=self.history:
            tmp = self.history_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(history,ensure_ascii=False),'utf8')
            tmp.replace(self.history_path)
            self.history = history

    def restore(self,num:int):
        if num in self.observer.tiers:
            self.restore_chest(num)
        elif num in self.done:
            self.save([n for n in self.done if n!=num])
            self.tracker.suppressed.add(num)
            self.plan.route.clear()
            self.plan.skipped.discard(num)
            self.notice = '已恢复显示'
            self.reward_until = time.monotonic()+3
            self.last_drawn = None

    def restore_chest(self, num:int):
        if num not in self.observer.tiers or (num not in self.inferred and num not in self.done):
            return
        keep = self.keep | {num}
        tmp = self.keep_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(sorted(keep)), 'utf8')
        tmp.replace(self.keep_path)
        self.keep = keep
        if num in self.inferred:
            self.save([n for n in self.inferred if n!=num],True)
        if num in self.done:
            self.save([n for n in self.done if n!=num])
        self.observer.pending = self.observer.active = None
        self.tracker.chest = None
        self.plan.skipped.discard(num)
        self.plan.route.clear()
        self.notice = '已恢复显示'
        self.reward_until = time.monotonic()+3
        self.last_drawn = None

    def on_map(self,e):
        if e.widget==self.root and self.minimized and not gui.IsIconic(self.play.panel()):
            self.minimized = False
            self.last_drawn = None

    def drop(self,e):
        if not self.anchor:
            return
        dx,dy = self.anchor
        self.anchor = None
        if self.ui.floating and not self.play.hwnd and getattr(self,'moved',False):
            frame = (0,0,self.root.winfo_screenwidth(),self.root.winfo_screenheight())
            self.pad.position = snap(frame,e.x_root-dx,e.y_root-dy)
            self.pad.save()
            self.position(int(self.cv['width']),int(self.cv['height']))

    def drag(self, e):
        if self.anchor:
            self.moved = True
            x,y = e.x_root-self.anchor[0],e.y_root-self.anchor[1]
            if self.ui.floating:
                frame = (0,0,self.root.winfo_screenwidth(),self.root.winfo_screenheight())
                self.pad.position = snap(frame,x,y)
            width,height = int(self.cv['width']),int(self.cv['height'])
            if self.play.hwnd:
                self.root.geometry(f'{x:+d}{y:+d}')
            else:
                self.origin = (max(0,min(x+width//2,self.root.winfo_screenwidth())),
                               max(0,min(y,self.root.winfo_screenheight()-height-52)))
                self.position(width,height)

    def observe(self, image: Image.Image):
        previous = self.observer.pending
        if self.fix:
            close = nearby(self.fix, self.points, set(self.done), False)
            prompt = capture(True, True) if close and close[0][0] <= 6 else None
            inferred = self.observer.update(image, self.fix, set(self.done), self.inferred, prompt)
            # 找回的点位只阻止推测隐藏，仍可通过交互和奖励确认。
            inferred = [n for n in inferred if n not in self.keep and
                        (n not in self.plan.mechanisms or self.plan.mechanisms[n] in self.done)]
            if inferred != self.inferred:
                added = len(set(inferred)-set(self.inferred))
                if added:
                    self.notice = f'疑似已开 {added} 只'
                    self.reward_until = time.monotonic()+3
                self.save(inferred, True, '图标消失推测')
                self.last_drawn = None
        self.check_reward(self.observer.pending != previous)

    def check_reward(self, prompt_visible: bool) -> None:
        # 即使已经走远或小地图被动画遮挡，也要继续检查刚刚交互的箱子。
        if not self.observer.awaiting_reward():
            return
        strip = capture(reward=True,wide=True)
        if strip is None:
            return
        num = self.observer.read_reward(strip, prompt_visible)
        if num is not None and num not in self.done:
            # 图像匹配和文字识别采用相同的相邻箱限制。
            if len(self.observer.candidates)>1 and self.observer.tiers[num]!=1:
                return
            self.confirm(num,'开箱奖励')
            self.notice = '奖励已记'
            self.reward_until = time.monotonic() + 3
            self.last_drawn = None

    def on_destroy(self,event):
        if event.widget==self.root:
            if self.slide_job is not None:
                self.root.after_cancel(self.slide_job)
                self.slide_job = None
            self.motion.cancel()
            self.play.keys.close()
            self.guide.close()
            self.stop_reader()

    def stop_reader(self):
        if self.reader:
            self.reader.close()
            self.reader = None
        self.tracker = Tracker(self.plan.spots)
        self.next_scan = 0.

    def reset_scan(self):
        self.scan_session += 1
        self.tracker.last_goal = self.tracker.last_event = None
        self.tracker.lock = self.tracker.chest = None
        self.tracker.lock_reward = self.tracker.chest_reward = False
        if 'observer' in vars(self):
            self.observer.active = self.observer.pending = None
            self.observer.empty.clear()
            self.observer.group_clear.clear()
            self.observer.group_origin = None

    def read_tasks(self,focus):
        self.reader_until = time.monotonic()+15
        if not self.reader:
            self.reader = Reader()
        reader = self.reader
        now = time.monotonic()
        if not reader.results.empty():
            regions,(at,window,session,fix,under) = reader.results.get_nowait()
            if (window==focus and session==self.scan_session and under==self.under
                    and now-at<1.5 and gui.GetForegroundWindow()==window):
                self.apply_text(regions,fix,under,at)
        if reader.busy or reader.failed or now<self.next_scan:
            return
        self.next_scan = now+.30
        covers = [self.guide.bounds] if self.guide.bounds else []
        if self.play.frame in (None,'完整面板') and self.root.winfo_ismapped():
            x,y = self.root.winfo_rootx(),self.root.winfo_rooty()
            covers.append((x,y,x+self.root.winfo_width(),y+self.root.winfo_height()))
        scan_buttons = False
        if self.pad.chests and not self.under:
            lock = self.tracker.near_lock(self.fix,False)
            scan_buttons = (self.tracker.lock or self.tracker.chest or (lock and lock not in self.done)
                            or any(n not in self.done for n in self.tracker.near_chests(self.fix,False)))
        parts = task_regions(covers,True) if scan_buttons else task_regions(covers)
        if parts and gui.GetForegroundWindow()==focus:
            reader.submit(parts,(now,focus,self.scan_session,self.fix,self.under))

    def apply_text(self,regions,fix,under,at):
        prior = self.tracker.current,self.tracker.step
        event = self.tracker.feed(regions,fix,under,at,set(self.done))
        if prior!=(self.tracker.current,self.tracker.step):
            self.last_drawn = None
        if event and (self.pad.chests or event[0] not in self.plan.chests):
            n,source = event
            self.notice = '奖励已记' if n in self.tracker.chests else self.plan.spots[n].category+'已记'
            self.reward_until = time.monotonic()+3
            self.confirm(n,source)
            self.last_drawn = None

    def process_frame(self, image: Image.Image, focus: int) -> None:
        now = time.monotonic()
        frame = image.tobytes()
        # 连续相同的小地图不累计开箱证据，角色站着不动时也不把旧画面当作新位置。
        if frame == self.last_frame and (self.fix or self.locator.candidate):
            if self.observer.active and not self.observer.awaiting_reward() and now-self.observer.active[2]>1.6:
                self.observer.active = None
            if now-self.frame_time >= .4:
                self.observer.empty.clear()
                self.observer.group_clear.clear()
                self.observer.group_origin = None
            if self.pad.chests and self.observer.awaiting_reward():
                prompt = capture(True, True)
                if prompt is not None:
                    self.check_reward(self.observer.sees_prompt(prompt))
            self.read_tasks(focus)
            return
        self.last_frame,self.frame_time = frame,now
        previous = self.locator.last
        self.fix = self.locator.track(image)
        if previous and self.fix and math.hypot(previous.x-self.fix.x,previous.y-self.fix.y)>24:
            self.reset_scan()
        self.status = '复核位置' if self.locator.candidate else '已定位' if self.fix else '未匹配'
        if self.under and self.fix:
            self.entry_fix = self.fix
        elif not self.under and self.pad.chests and HAS_TEMPLATES:
            self.observe(image)
        self.read_tasks(focus)

    def tick(self):
        self.tick_job = None
        if not self.live:
            return
        image = None
        active = None
        try:
            image = capture()
            focus = gui.GetForegroundWindow()
            if image is not None and game_window(focus,gui):
                active = focus
                x,y,w,h = hud_bounds(focus,*gui.GetClientRect(focus)[2:])
                self.dock(*gui.ClientToScreen(focus,(x,y)),w,h)
                self.process_frame(image,focus)
            else:
                image = None
                self.status = '已暂停' if self.fix else '等待游戏'
        except Exception as exc:
            self.fix, self.status = None, '截取失败'
            self.problem = str(exc)[:28]
        self.play.focus(active)
        self.play.expire()
        if self.minimized and not gui.IsIconic(self.play.panel()):
            self.minimized = False
            self.last_drawn = None
        if image is None or self.status=='截取失败':
            self.last_frame = None
            self.reset_scan()
            if 'locator' in vars(self):
                self.locator.last = self.locator.candidate = None
            if self.reader and time.monotonic()>=self.reader_until:
                self.stop_reader()
        if self.status != '已定位' or self.under:
            if self.under or not self.observer.awaiting_reward():
                self.observer.active = None
            self.observer.empty.clear()
            self.observer.group_clear.clear()
            self.observer.group_origin = None
            self.observer.group_blocked = False
        if self.under:
            self.tracker.chest = self.tracker.lock = None
            self.observer.pending = None
            if self.fix is None and self.entry_fix:
                self.fix,self.status = self.entry_fix,'入口参考'
        key = (self.status,self.reward_active(),self.observer.group_blocked,bool(self.reader and self.reader.failed),
               self.play.locating(),bool(self.fix and self.fix.score>=.55),
               (self.fix.x, self.fix.y, self.fix.angle) if self.fix else None)
        if key != self.last_drawn:
            self.render()
            self.last_drawn = key
        elif self.play.approach:
            self.update_guide()
        self.tick_job = self.root.after(80 if self.status=='已定位' else 300, self.tick)

    def reward_active(self):
        return time.monotonic()<self.reward_until

    def summary(self):
        d,_,x,y,t,_ = self.boxes[0]
        if self.walk:
            d,x,y = self.next_turn()
        if self.atlas.entry:
            d,x,y = offset(self.fix,self.atlas.entry)
            t = '入口'
        if self.password and not self.under:
            return '附近密码  ' + self.password
        return f'{direction(x,y)} {distance(d)} {t}'

    def describe(self,row):
        d,n,x,y,_,_ = row
        if self.walk and n==self.boxes[0][1]:
            d,x,y = self.next_turn()
            return f'向{direction(x,y)}  沿街{distance(d)}'
        floor = INFO.get(n,{}).get('floor')
        return FLOORS[floor]['label'] if floor else f'{direction(x,y)}  直线{distance(d)}'

    def next_turn(self) -> tuple[float,float,float]:
        x,y = next(p for p in self.walk if math.hypot(*p)>8)
        return length_of(self.walk),x,y

    def render(self,navigate:bool=False):
        self.motion.cancel()
        self.draw_content()
        self.motion.present(navigate)
        if self.ui.selection:
            if any(b[:4]==self.ui.selection for b in self.ui.hits):
                self.ui.highlight()
            else:
                self.ui.selection = None

    def draw_content(self):
        self.cv.delete('all')
        self.assets.begin_frame()
        self.ui.hits.clear()
        self.ui._radii.clear()
        self.ui.point()
        hidden = set(self.done)
        hidden.update(self.book.blocked(set(self.done)))
        if self.live and not self.pad.chests:
            hidden.update(self.plan.chests)
        if self.filtering:
            hidden.update(self.inferred)
        self.boxes = self.plan.targets(self.fix,hidden,self.under) if self.fix else []
        self.password = self.plan.password(self.fix,self.under,hidden) if self.fix else ''
        self.atlas.track()
        self.book.track()
        self.walk = []
        if self.boxes and self.plan.enabled and not self.under:
            target = self.plan.spots[self.boxes[0][1]]
            self.walk = self.roads.directions(self.fix,(target.x,target.y))
        self.update_guide()
        if self.play.draw():
            return
        self.resize()
        if self.ui.draw_page():
            return
        self.ui.top()
        if self.compact:
            self.ui.frame_chrome(274, 42, header_h=42, radius=18)
            return
        wide = not self.live or self.ui.page or self.book.tab or self.atlas.expanded
        if self.book.tab:
            self.book.draw()
            for box in self.book.buttons:
                self.ui.area(*box)
        elif self.atlas.expanded:
            self.atlas.draw()
        elif not self.live:
            self.ui.route()
        if not self.fix and not self.live:
            self.ui.task_start()
            self.ui.frame_chrome(618 if wide else 274, 588, 274 if wide else None, header_h=42)
            return
        self.ui.controls()
        if self.fix:
            self.map_view(self.fix)
        else:
            self.wait_view()
        self.ui.footer()
        self.ui.frame_chrome(618 if wide else 274, 588, 274 if wide else None, header_h=42)

    def current_area(self) -> str:
        if self.pad.region and self.fix and self.status=='已定位' and not self.under:
            return district(self.fix.x,self.fix.y)
        return ''

    def update_guide(self):
        if self.minimized:
            self.guide.hide()
            return
        if not self.play.preview_quest():
            self.play.preview_scene()
        peek = self.play.peek
        if not self.live or not self.play.hwnd or self.play.pending_game or (not self.hud and not peek):
            self.guide.hide()
            return
        hint = self.play.hint or (self.notice if self.reward_active() else '')
        if self.play.mode=='隐藏' and not hint and not peek:
            self.guide.hide()
            return
        if peek=='quest':
            q = QUESTS[self.tracker.current]
            step = self.tracker.step
            progress = '任务步骤' if step is None else f'第 {step+1} 步'
            self.guide.show(hint or f"{q['title']}   {progress}",0,0)
            return
        area = self.current_area() if self.play.mode!='仅箭头' else ''
        if self.status not in ('已定位','入口参考') or not (self.boxes or self.password):
            if peek or (not hint and self.play.locating() and self.play.mode=='精简'):
                hint = '暂无目标，请检查筛选' if self.fix else '定位中 · 请露出小地图'
            if hint or area:
                self.guide.show(hint or area,0,0)
            else:
                self.guide.hide()
            return
        if self.atlas.entry:
            d,x,y = offset(self.fix,self.atlas.entry)
            floor = FLOORS[INFO[self.atlas.target]['floor']]['label']
            text = f'入口 · {floor}   {distance(d)}'
        elif self.password and not self.under and (not self.boxes or
                (not peek and self.play.mode!='仅箭头')):
            text,x,y = '锁箱密码   '+self.password,0,0
        else:
            d,n,x,y,_,_ = self.boxes[0]
            mode = '直线' if d>=32 else ''
            if self.walk:
                d,x,y = self.next_turn()
                mode = '沿街'
            text = f'{self.plan.spots[n].name[:8]}   {mode}{distance(d)}'
            diff = relative(self.atlas.reference,n)
            if diff and diff!='大致同高':
                text += '  '+diff
        if self.play.mode=='仅箭头' and not peek:
            text = ''
        self.guide.show(hint or text,x,y)

    def wait_view(self):
        p = self.pal
        self.ui.tile(10, 76, 254, 216, p['panel'], 16)
        ring_cols = ('#e5e5ec', '#d8d8e2', '#c8c8d4') if p['mode'] == 'light' else ('#22222a', '#2c2c36', '#3a3a46')
        for rad, col in zip((82, 54, 28), ring_cols):
            self.cv.create_oval(*map(self.p, (137 - rad, 184 - rad, 137 + rad, 184 + rad)), outline=col, width=max(1, self.p(1.1)))
        self.cv.create_line(*map(self.p, (137, 102, 137, 266)), fill=p['edge'], width=1)
        self.cv.create_line(*map(self.p, (55, 184, 219, 184)), fill=p['edge'], width=1)
        emblem = self.assets.emblem(self.p(44), active=True, mode=p['mode'])
        self.assets.hold(emblem)
        self.cv.create_image(self.p(137), self.p(184), image=emblem)
        prompt = {'等待游戏': '切回白银之城，进入街道', '未匹配': '请露出完整的圆形小地图',
                  '截取失败': getattr(self, 'problem', '无法截取小地图')}
        self.label(137, 322, prompt.get(self.status, self.status), 13, p['text'], 'center', True)
        self.label(137, 355, '匹配小地图后自动显示附近目标', 11.5, p['dim'], 'center')

    def map_view(self, fix: Fix):
        p = self.pal
        count = len(self.plan.route) if self.overview else 1
        span = max((row[0] for row in self.boxes[:count]),default=163)
        if self.walk:
            span = max(span,*(math.hypot(*pt) for pt in self.walk))
        if self.atlas.entry:
            span = max(span,offset(fix,self.atlas.entry)[0])
        n = self.atlas.target
        if n in QUESTS:
            for x,y in zones(n,self.book.log.step(n)):
                span = max(span,math.hypot(x-fix.x,y-fix.y)+2)
        view = View(fix, span, self.perspective and not self.overview)
        self.view = view
        patch = view.background(self.streets, self.p(254), self.p(216))
        framed = round_image(
            ImageEnhance.Brightness(patch).enhance(.82),
            self.p(14),
            border=p['img_border'],
            scrim_top=self.p(34) if self.boxes else 0,
            scrim_bottom=self.p(32) if (self.atlas.entry or self.under) else 0,
        )
        self.photo = ImageTk.PhotoImage(framed)
        self.cv.create_image(self.p(10), self.p(76), image=self.photo, anchor='nw')
        self.book.outline(view)
        self.markers(view)
        if not self.boxes:
            if self.password:
                self.label(137,309,'附近锁箱密码  '+self.password,13,p['gold'],'center',True)
            hint = '没有可用目标，请调整筛选或楼层'
            if self.live and not self.pad.chests:
                hint = '宝箱探查已关，可筛选其他目标'
            if self.plan.selected.intersection(('差事','轶闻')) and not self.under:
                hint = '暂无路线，攻略跟随游戏任务栏' if self.live else '暂无目标，点任务查看前置条件'
            self.label(137,358,hint,12,p['dim'],'center')
            return
        target = self.plan.spots[self.boxes[0][1]]
        prefix = '我' if self.live and self.status=='已定位' else '起点'
        self.label(12,307,f'{prefix}  {fix.x*2}, {fix.y*2}',10.5,p['dim'])
        self.label(262,307,f'目标  {int(target.x*2)}, {int(target.y*2)}',10.5,p['gold'],'e')
        self.label(18,89,target.name[:11],11,'#f4f4f5',bold=True)
        detail = target.tip or (f'路线 · {len(self.plan.route)} 站' if self.plan.enabled else '就近')
        if self.atlas.entry:
            detail = FLOORS[INFO[self.atlas.target]['floor']]['label']+' · 入口优先'
        elif n in QUESTS:
            detail = '查找范围' if 'bounds' in QUESTS[n] else '任务参考点'
        elif self.password:
            detail = '附近密码  ' + self.password
        elif relative(self.atlas.reference,self.atlas.target):
            detail = '较参照'+relative(self.atlas.reference,self.atlas.target)
        self.label(256,89,detail,11,'#f3d89c','e',True)
        self.ui.targets(self.describe)

    def markers(self, view: View):
        pins, used = [], [(137,190)]
        dark_rim = '#111114'
        gold_pin = '#f0cc7c'
        silver_pin = '#f4f4f5'
        if self.plan.enabled and (self.overview or not self.walk):
            self.route_line(view)
        if self.walk:
            line = [view.project(*pt) for pt in self.walk]
            for i,(a,b) in enumerate(zip(line,line[1:])):
                if a and b and a!=b:
                    dash = (4,3) if i in (0,len(line)-2) else ()
                    self.cv.create_line(*map(self.p,(*a,*b)),fill=dark_rim,width=self.p(4.2),dash=dash)
                    self.cv.create_line(*map(self.p,(*a,*b)),fill=gold_pin,width=self.p(2.2),dash=dash)
        rows = self.boxes[:len(self.plan.route)] if self.overview else self.boxes
        for i, (_,num,dx,dy,_,_) in enumerate(rows):
            pos = view.project(dx,dy)
            if pos is None or pos[1]<104:
                continue
            x,y = pos
            color = self.plan.spots[num].color
            if i >= 3:
                self.cv.create_oval(*map(self.p,(x-3.8,y-3.8,x+3.8,y+3.8)), fill=color,outline=dark_rim)
                continue
            tx,ty = badge(x,y,used)
            if ty<112:
                ty = y+26
            used.append((tx,ty))
            pins.append((i,x,y,tx,ty,gold_pin if i==0 else color))
            if i==0 and not self.atlas.entry and not self.walk:
                self.cv.create_line(*map(self.p,(137,190,x,y)),fill=dark_rim,width=self.p(3.6),dash=(5,4))
                self.cv.create_line(*map(self.p,(137,190,x,y)),fill=gold_pin,width=self.p(2),dash=(5,4))
        for i,x,y,tx,ty,color in reversed(pins):
            self.cv.create_line(*map(self.p,(x,y,tx,ty)),fill=dark_rim,width=self.p(4))
            self.cv.create_line(*map(self.p,(x,y,tx,ty)),fill=color,width=self.p(2))
            self.cv.create_oval(*map(self.p,(x-6,y-4,x+6,y+4)),fill=dark_rim,outline=color,width=self.p(1.5))
            self.cv.create_oval(*map(self.p,(x-2,y-2,x+2,y+2)),fill=color,outline='')
        self.cv.create_polygon(*map(self.p,(137,178,129,198,137,194,145,198)),
                               fill=silver_pin,outline=dark_rim,width=self.p(1.6))
        for i,x,y,tx,ty,color in reversed(pins):
            self.cv.create_oval(*map(self.p,(tx-10,ty-9,tx+10,ty+12)), fill=dark_rim,outline=dark_rim)
            self.cv.create_oval(*map(self.p,(tx-10,ty-10,tx+10,ty+10)),fill=color,outline=dark_rim,width=max(1,self.p(1.2)))
            self.label(tx,ty,str(i+1),11.5,dark_rim,'center',True)
        if self.atlas.entry:
            d,dx,dy = offset(self.fix,self.atlas.entry)
            pos = view.project(dx,dy)
            if pos:
                u,v=pos
                self.cv.create_line(*map(self.p,(137,190,u,v)),fill=dark_rim,width=self.p(3.8))
                self.cv.create_line(*map(self.p,(137,190,u,v)),fill=silver_pin,width=self.p(2),arrow='last')
                self.ui.tile(u-14,v-9,28,18,silver_pin,7,outline=dark_rim)
                self.label(u,v,'入口',9.5,dark_rim,'center',True)
            self.label(18,280,f'入口 {self.atlas.entry}  {direction(dx,dy)} {distance(d)}',10.5,'#f4f4f5',bold=True)
            self.label(255,280,'地表参考',10,'#b4b4be','e')
        elif self.under:
            self.label(18,280,'地表投影 · 楼层未收录',10.5,'#b4b4be')

    def route_line(self, view: View):
        previous = None
        for _,_,dx,dy,*_ in self.boxes[:len(self.plan.route)]:
            pos = view.project(dx,dy)
            if previous and pos:
                coords = tuple(map(self.p,(*previous,*pos)))
                self.cv.create_line(*coords,fill='#111114',width=self.p(4))
                self.cv.create_line(*coords,fill='#e4e4e7',width=self.p(2),arrow='last',
                                    dash=(4,3) if self.walk else ())
            previous = pos


def show_desktop(root:tk.Tk):
    # 无边框的设置窗也要能从任务栏找回。游戏内的透明指引仍保持工具窗口样式。
    root.update_idletasks()
    hwnd = gui.GetParent(root.winfo_id())
    flags = gui.GetWindowLong(hwnd,wc.GWL_EXSTYLE)
    gui.SetWindowLong(hwnd,wc.GWL_EXSTYLE,(flags & ~wc.WS_EX_TOOLWINDOW) | wc.WS_EX_APPWINDOW)
    root.deiconify()


if __name__ == '__main__':
    wait_for_desktop()
    root = tk.Tk()
    root.withdraw()
    try:
        app = Radar(root)
        wait_for_desktop()
        show_desktop(root)
        root.mainloop()
    except Exception as err:
        messagebox.showerror('寻宝雷达', str(err))
        raise
