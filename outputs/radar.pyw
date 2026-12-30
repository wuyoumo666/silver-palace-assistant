import sys
import os
import subprocess
import threading
from dataclasses import dataclass
from itertools import product
from ui_font import FAMILY
import time
from pathlib import Path
sys.dont_write_bytecode = True

# 实时识别只用小向量。首次导入 NumPy 前限制 OpenBLAS 的工作区，保留用户指定的线程设置。
if __name__ == '__main__' and not any(k in os.environ for k in (
        'OPENBLAS_NUM_THREADS','OPENBLAS_DEFAULT_NUM_THREADS','GOTO_NUM_THREADS','OMP_NUM_THREADS')):
    os.environ['OPENBLAS_NUM_THREADS'] = '1'

try:
    from capture import (capture, capture_problem, game, game_window, gui, task_regions,
                         hud_bounds, screenshot_maps, chest_scene, hdr_enabled)
except ImportError as exc:
    if __name__ == '__main__':
        from tkinter import messagebox
        messagebox.showerror('寻宝雷达 · 缺少依赖', f'{exc}\n请在项目根目录执行\npython -m pip install -r requirements.txt')
    raise

from locator import ROOT, DATA_DIR, FROZEN, BASE, LIBRARY, Locator, Fix, nearby


def wait_for_desktop():
    # Windows 上 Tk 首次显示可能激活面板。只在启动时等游戏切到后台。
    while game():
        time.sleep(.25)


def open_data_directory():
    import msvcrt
    from tkinter import messagebox
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        lock = (DATA_DIR / 'radar.lock').open('a+b')
    except OSError:
        messagebox.showerror('寻宝雷达', f'无法写入数据目录，请检查空间和权限。\n{DATA_DIR}')
        sys.exit(1)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        messagebox.showinfo('寻宝雷达', '助手已经在运行。更新地图前，请先退出原窗口。')
        sys.exit()
    return lock


if __name__ == '__main__' and FROZEN:
    data_lock = open_data_directory()
    if len(sys.argv) == 2 and Path(sys.argv[1]).exists():
        sys.argv.insert(1, '--import-library')


if __name__ == '__main__' and BASE == LIBRARY:
    from library_import import ready
    if '--import-library' in sys.argv or not ready(BASE):
        from library_setup import prepare
        wait_for_desktop()
        source = Path(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == '--import-library' else None
        if not prepare(BASE, source):
            sys.exit()
    (DATA_DIR / 'library-user').mkdir(exist_ok=True)

from diagnostics import RecognitionLog, build_diagnosis, export_diagnosis
from extras import (APP_VERSION, RESPAWN_HOURS, RespawnStore, ProfileStore, _atomic_write,
                    encode_share_code, decode_share_code, check_update)
from task_reader import Reader
from task_tracker import LOCAL, PROMPT_RADIUS, Tracker
import tkinter as tk
import win32con as wc
from tkinter import messagebox, filedialog
from functools import cached_property
import json
import math
from PIL import Image, ImageTk, ImageEnhance
from streets import Streets
from roads import Roads, Point, length_of
from observations import (Observer, HAS_VISION as HAS_TEMPLATES, MIN_PASS_DIST, PASS_APPROACH_DIST,
                          strip_tier, opening_effect, glow_visible)
from navigation import View, distance, badge, live_layout, district
from explore import Planner
from desk import Desk
from docking import place, snap
from motion import PageMotion
from guide import Guide, ease
from island import compact_elevation
from gamepad import Controls, KEYBOARD, START_HINT
from play import Play
from atlas_data import INFO, BY_ID, FLOORS, offset, relative, load_progress, export_progress
from atlas_panel import Atlas
from quests import QUESTS, close_enough, zones
from quest_panel import QuestPanel
from theme import palette, TkAssetCache, round_image

STATE = DATA_DIR / 'library-user' if BASE == LIBRARY else ROOT
SAVE = STATE / 'progress.json'
AUTO = STATE / 'inferred.json'


def direction(dx: float, dy: float) -> str:
    if math.hypot(dx, dy) < 2:
        return '此处'
    i = round(math.atan2(dx, -dy) * 4 / math.pi) % 8
    return ('上', '右上', '右', '右下', '下', '左下', '左', '左上')[i]


@dataclass
class LocationFrame:
    image: Image.Image
    context: tuple[int,int,bool]
    at: float
    predict: bool
    pixels: bytes = b''
    fix: Fix | None = None
    reviewing: bool = False
    error: Exception | None = None


class LocationWorker:
    """定位器只在工作线程内使用。输入和输出各留最新一帧。"""
    def __init__(self, city: Image.Image, locator: Locator | None = None):
        self.condition = threading.Condition()
        self.pending: LocationFrame | None = None
        self.result: LocationFrame | None = None
        self.context = None
        self.closed = False
        self.thread = threading.Thread(target=self.run,args=(city,locator),name='RadarLocator',daemon=True)
        self.thread.start()

    def submit(self, frame: LocationFrame) -> None:
        with self.condition:
            if not self.closed:
                self.context = frame.context
                self.pending = frame
                self.condition.notify()

    def take(self) -> LocationFrame | None:
        with self.condition:
            result,self.result = self.result,None
            return result

    def clear(self, close: bool = False) -> None:
        with self.condition:
            self.pending = self.result = self.context = None
            self.closed |= close
            self.condition.notify()

    def run(self, city: Image.Image, loc: Locator | None) -> None:
        previous = None
        while True:
            with self.condition:
                self.condition.wait_for(lambda:self.closed or self.pending is not None
                                        or (previous is not None and self.context is None))
                if self.closed:
                    return
                if self.pending is None:
                    previous = None
                    continue
                frame,self.pending = self.pending,None
            try:
                if loc is None:
                    loc = Locator(city)
                if previous is None or previous.context!=frame.context:
                    loc.reset()
                    previous = None
                loc.motion_predict = frame.predict
                frame.pixels = frame.image.tobytes()
                if (previous and frame.pixels==previous.pixels and (previous.fix or previous.reviewing)):
                    loc.stop_motion()
                    frame.fix,frame.reviewing = previous.fix,previous.reviewing
                else:
                    frame.fix = loc.track(frame.image)
                    frame.reviewing = loc.candidate is not None
                previous = frame
            except Exception as exc:
                frame.error = exc
                previous = None
            with self.condition:
                if frame.context==self.context:
                    self.result = frame
                else:
                    previous = None
            frame = None


class Radar:
    def __init__(self, root: tk.Tk, *, auto_exit: bool = False):
        self.root = root
        self.scale = min(2.2, (root.winfo_screenheight()-102)/Desk.PAGE_H,
                         (root.winfo_screenwidth()-45)/Desk.PAGE_W, max(1.2,root.winfo_screenheight()/760))
        self.manual_scale = self.scale
        self.frame_rect = None
        self.perspective = True
        data = json.loads((BASE / 'chests.json').read_text('utf8'))
        self.points, self.areas = data['points'], data['districts']
        # 离线撤销只需要原始宝箱编号，避免为查询类型加载整张定位底图。
        self.chest_ids = frozenset(row[0] for row in self.points)
        self.plan = Planner(self.points)
        # 路过检查还要避让包裹和已配对机关，不能借用开箱候选或改动奖励归属规则。
        self.pass_spots = {n:s for n,s in self.plan.spots.items() if not s.underground
                           and (n in self.plan.chests or s.category in ('邮筒','包裹','解谜'))}
        self.pass_cells: dict[tuple[int,int],list[int]] = {}
        for n,s in self.pass_spots.items():
            cell = math.floor(s.x/PASS_APPROACH_DIST),math.floor(s.y/PASS_APPROACH_DIST)
            self.pass_cells.setdefault(cell,[]).append(n)
        self.ocr_neighbors = tuple(s for s in self.plan.spots.values() if not s.underground
                                   and s.category in (*LOCAL,'保险箱','包裹','邮筒'))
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
        self.extra_path = SAVE.with_name('gucia_extra.json')
        self.linked_path = SAVE.with_name('linked_mechanisms.json')
        self._last_backup = 0.0
        self.load_quests()
        self.inferred = json.loads(AUTO.read_text('utf8')) if AUTO.exists() else []
        self.keep_path = SAVE.with_name('keep_visible.json')
        self.keep = set(json.loads(self.keep_path.read_text('utf8'))) if self.keep_path.exists() else set()
        self.inferred = [n for n in self.inferred if n not in self.keep and n not in self.done]
        self.history_path = SAVE.with_name('auto_records.json')
        self.history = json.loads(self.history_path.read_text('utf8')) if self.history_path.exists() else []
        self.history = [row for row in self.history if row[0] in self.done or row[0] in self.inferred]
        self.reader = None
        self.debug_capture = None
        self.last_engine = ''
        self.reader_until = 0.
        self.bad_frame = ''
        self.bad_count = 0
        self.diagnostics = RecognitionLog(SAVE.with_name('recognition.log'))
        self.tracker = Tracker(self.plan.spots,self.report)
        self.deferred_path = SAVE.with_name('deferred.json')
        self.deferred = self.plan.deferred
        self.deferred_head: int | None = None
        self.load_deferred()
        self.filter_path = SAVE.with_name('filters.json')
        if self.filter_path.is_file():
            try:
                saved_filters = json.loads(self.filter_path.read_text('utf8'))
                if isinstance(saved_filters, list):
                    valid = {k for k in saved_filters if k in self.plan.categories}
                    if valid:
                        self.plan.selected = valid
            except (OSError, ValueError, TypeError):
                pass
        self.respawns = RespawnStore(SAVE.with_name('respawn.json'))
        self.profiles = ProfileStore(SAVE.parent)
        self.web_panel = None
        self.next_scan = 0.
        self.fast_target = None
        self.scan_session = 0
        self.scan_window: int | None = None
        self.worker: LocationWorker | None = None
        self.location_context = None
        self.next_frame = 0.
        self.last_location = None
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
        self.restart = self.closing = self.minimized = False
        root.protocol('WM_DELETE_WINDOW',self.request_close)
        root.title('白银之城 · 寻宝雷达')
        ico = ROOT / 'ui' / 'app.ico'
        if ico.is_file():
            try:
                root.iconbitmap(default=str(ico))
            except tk.TclError:
                pass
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
        if not auto_exit:
            self.render()

    @cached_property
    def city(self) -> Image.Image:
        with Image.open(BASE/'city.png') as image:
            return image.convert('RGB')

    @cached_property
    def gray_city(self) -> Image.Image:
        # 实时定位和宝箱观察共用只读灰度图，彩色图留到绘制地图时再加载。
        if 'city' in vars(self):
            return self.city.convert('L')
        with Image.open(BASE/'city.png') as image:
            return image.convert('L') if image.mode=='RGB' else image.convert('RGB').convert('L')

    @cached_property
    def streets(self) -> Streets:
        return Streets(lambda: self.city)

    @cached_property
    def roads(self) -> Roads:
        return Roads()

    @cached_property
    def locator(self) -> Locator:
        loc = Locator(self.gray_city)
        loc.motion_predict = self.pad.motion_predict
        return loc

    @cached_property
    def observer(self) -> Observer:
        return Observer(self.gray_city,self.points,self.report)

    @property
    def chests_visible(self) -> bool:
        return not self.live or self.pad.chests

    def report(self, reason: str, *ids: int):
        if self.live:
            self.diagnostics(reason,*ids)
            if self.debug_capture is not None:
                self.debug_capture.report(reason,ids)

    def set_debug_capture(self, enabled: bool) -> None:
        if enabled == (self.debug_capture is not None):
            return
        if not enabled:
            self.root.after_cancel(self.debug_job)
            self.debug_capture.close()
            self.debug_capture = None
            return
        from debug_capture import DebugCapture
        base = DATA_DIR if FROZEN else ROOT.parent/'work'
        self.debug_capture = DebugCapture(base/'debug_captures')
        self.poll_debug_capture()

    def poll_debug_capture(self) -> None:
        debug = self.debug_capture
        debug.trim(time.monotonic())
        while not debug.finished.empty():
            trigger,debug.status = debug.finished.get_nowait()
            if trigger=='F6' and self.live and self.play.hwnd:
                self.play.notify(debug.status)
                self.last_drawn = None
        self.debug_job = self.root.after(200,self.poll_debug_capture)

    def save_debug_capture(self, trigger: str) -> str:
        debug = self.debug_capture
        if debug is None:
            return '请先开启漏记现场采集'
        started = debug.save(debug.snapshot(self,trigger))
        if trigger=='F6' and not started:
            self.play.notify(debug.status)
            self.last_drawn = None
        return debug.status

    def open_data(self):
        try:
            os.startfile(DATA_DIR)
        except OSError:
            messagebox.showerror('无法打开文件夹',str(DATA_DIR),parent=self.root)

    def mark_respawn(self, spot_id: int, ttl: int | None = None) -> float:
        spot = self.plan.spots.get(spot_id)
        category = spot.category if spot else ''
        due = self.respawns.mark(spot_id, category, ttl=ttl)
        self.plan.route.clear()
        self.last_drawn = None
        return due

    def reset_respawn(self, spot_id: int) -> bool:
        changed = self.respawns.reset(spot_id)
        if changed:
            self.plan.route.clear()
            self.last_drawn = None
        return changed

    def load_quests(self) -> None:
        self.done = json.loads(SAVE.read_text('utf8')) if SAVE.exists() else []
        self.extra = set(json.loads(self.extra_path.read_text('utf8'))) if self.extra_path.exists() else set()
        # 旧版把部分任务和收集项存在网站独有点位中。读取时合并，第一次变更时再保存。
        legacy = self.extra & BY_ID.keys()
        self.done.extend(BY_ID[k] for k in sorted(legacy) if BY_ID[k] not in self.done)
        self.extra -= legacy
        self.legacy_quests = bool(legacy)
        self.linked = set(json.loads(self.linked_path.read_text('utf8'))) if self.linked_path.is_file() else set()
        self.write_progress(self.done,loading=True)
        self.book = QuestPanel(self,SAVE)

    def reload_profile_state(self) -> None:
        self.set_debug_capture(False)
        self.reset_scan('中断：切换存档')
        self.load_quests()
        self.tracker = Tracker(self.plan.spots,self.report)
        self.__dict__.pop('observer',None)
        self.play.peek = self.play.quest_shown = None
        self.reward_until = 0.
        self.inferred = json.loads(AUTO.read_text('utf8')) if AUTO.exists() else []
        self.keep = set(json.loads(self.keep_path.read_text('utf8'))) if self.keep_path.exists() else set()
        self.inferred = [n for n in self.inferred if n not in self.keep and n not in self.done]
        self.history = json.loads(self.history_path.read_text('utf8')) if self.history_path.exists() else []
        self.history = [row for row in self.history if row[0] in self.done or row[0] in self.inferred]
        self.load_deferred()
        self.respawns.load()
        self.plan.route.clear()
        self.plan.skipped.clear()
        self.last_drawn = None

    def create_profile(self, name: str, note: str = '') -> str:
        created = self.profiles.create(name, note)
        return self.switch_profile(created)

    def switch_profile(self, name: str) -> str:
        if SAVE.is_file():
            self.backup_progress(force=True)
        active = self.profiles.switch(name)
        self.reload_profile_state()
        return active

    def export_share_code(self) -> str:
        route = self.plan.route[:16] if self.plan.route else []
        return encode_share_code(self.plan.selected, route)

    def import_share_code(self, code: str) -> dict[str, list]:
        parsed = decode_share_code(code, self.plan.categories)
        if not parsed['selected']:
            raise ValueError('分享码中没有当前地图可用的点位分类')
        self.plan.selected = set(parsed['selected'])
        self.save_filters()
        self.plan.route.clear()
        if parsed['route']:
            valid_route = [n for n in parsed['route'] if n in self.plan.spots]
            if valid_route:
                self.plan.route = valid_route
        self.last_drawn = None
        return parsed

    def set_motion_predict(self, enabled: bool) -> None:
        self.pad.motion_predict = bool(enabled)
        self.pad.save()
        if 'locator' in vars(self):
            self.locator.motion_predict = self.pad.motion_predict
            if not self.locator.motion_predict:
                self.locator.stop_motion()

    def check_for_updates(self, opener=None) -> dict[str, object]:
        return check_update(APP_VERSION, opener=opener)

    def open_web_ui(self, launch_browser: bool = True, auto_exit: bool = False) -> str:
        from web_panel import WebPanel
        if self.web_panel is None:
            self.web_panel = WebPanel(self, auto_exit=auto_exit)
        url = self.web_panel.start()
        if launch_browser:
            self.web_panel.open_window()
        return url

    def save_filters(self) -> None:
        try:
            ordered = [k for k in self.plan.categories if k in self.plan.selected]
            tmp = self.filter_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(ordered, ensure_ascii=False), 'utf8')
            tmp.replace(self.filter_path)
        except OSError:
            pass

    @property
    def backup_dir(self) -> Path:
        return SAVE.parent / 'backups'

    def backup_progress(self, force: bool = False) -> None:
        if not SAVE.is_file():
            return
        now = time.monotonic()
        if not force and self._last_backup and now - self._last_backup < 600:
            return
        try:
            self.backup_dir.mkdir(exist_ok=True)
            stamp = time.strftime('progress_%Y%m%d_%H%M%S')
            target = self.backup_dir / f'{stamp}.json'
            suffix = 1
            while target.exists():
                target = self.backup_dir / f'{stamp}_{suffix}.json'
                suffix += 1
            target.write_bytes(SAVE.read_bytes())
            self._last_backup = now
            files = sorted(self.backup_dir.glob('progress_*.json'), key=lambda p: (p.stat().st_mtime_ns, p.name))
            for stale in files[:-10]:
                try:
                    stale.unlink()
                except OSError:
                    pass
        except OSError:
            pass

    def build_diagnosis_text(self) -> str:
        backups = len(list(self.backup_dir.glob('progress_*.json'))) if self.backup_dir.is_dir() else 0
        reader = self.reader
        info = {
            'mode': '免安装版' if FROZEN else '源码运行',
            'screen': f'{self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}',
            'hdr': hdr_enabled(),
            'map_source': 'Gucia Library 导入版' if BASE == LIBRARY else '本机整合版',
            'total_spots': len(self.plan.spots),
            'has_templates': HAS_TEMPLATES,
            'ocr_preferred': self.pad.ocr,
            'ocr_engine': getattr(reader, 'engine', '') or self.last_engine,
            'ocr_failed': bool(reader and getattr(reader, 'failed', False)),
            'ocr_stats': getattr(reader, 'stats', None),
            'bad_frame': self.bad_frame,
            'done': len(self.done),
            'inferred': len(self.inferred),
            'deferred': len(self.deferred),
            'backups': backups,
            'recent_logs': self.diagnostics.tail(30),
        }
        return build_diagnosis(info)

    def export_diagnosis(self) -> None:
        text = self.build_diagnosis_text()
        out = SAVE.with_name('diagnosis_summary.txt')
        try:
            export_diagnosis(out, text)
        except OSError as exc:
            messagebox.showwarning('导出失败', str(exc), parent=self.root)
            return
        copied = False
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            copied = True
        except tk.TclError:
            pass
        summary_lines = [line for line in text.splitlines() if line.startswith(('屏幕尺寸：', '文字识别：', '环境自检：'))]
        tail = '\n\n已保存至 diagnosis_summary.txt' + ('，并已复制到剪贴板。' if copied else '。')
        messagebox.showinfo('环境自检与诊断摘要', '\n'.join(summary_lines) + tail, parent=self.root)

    def update_map(self):
        from library_setup import prepare
        from streets import close_tiles
        if BASE!=LIBRARY and not messagebox.askokcancel('导入 Library 地图',
                '旧版地图和进度将保留。导入后切换到独立的 Library 存档。',parent=self.root):
            return
        def pause():
            if self.live:
                self.manual(None)
                self.ui.return_bar()
            close_tiles()

        self.root.withdraw()
        if prepare(LIBRARY,None,self.root,before_import=pause):
            self.restart = self.closing = True
            self.root.destroy()
        else:
            self.root.deiconify()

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
            width = self.p(Desk.PAGE_W if wide and not self.compact else 274)
            height = self.p(42 if self.compact else Desk.PAGE_H)
        self.cv.config(width=width,height=height,bg=Desk.KEY)
        if not self.play.hwnd:
            self.position(width,height)

    def position(self,width:int,height:int):
        sw,sh = self.root.winfo_screenwidth(),self.root.winfo_screenheight()
        cx,top = self.origin
        if self.ui.floating and not self.anchor:
            x,top = place((0,0,sw,sh),(width,height),self.pad.position,in_game=False)
            cx = x+width//2
            self.origin = cx,top
        x = max(0,min(cx-width//2,sw-width))
        y = max(0,min(top,sh-height-52))
        self.motion.xy = x,y
        self.root.geometry(f'+{x}+{y}')

    def slide(self,from_game:bool=False):
        if self.motion.zoom:
            self.motion.cancel()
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

    def label(self, x, y, text, size=12, color=None, anchor='w', bold=False, limit=None):
        menu = self.ui.floating or self.ui.page in Desk.PAGES
        if menu:
            # 共用字号，减少首次进入各页时 Windows 加载不同字体的等待。
            if size <= 11.5:
                size = 13
            elif size <= 13:
                size = 14.5
            else:
                size = 16 if size <= 14.5 else 18
        px = self.p(size)
        weight = 'bold' if bold else 'normal'
        item = self.cv.create_text(self.p(x), self.p(y), text=text, anchor=anchor,
                                   fill=color or self.pal['text'], font=(FAMILY, -px, weight))
        if menu and limit and len(text)*size >= limit-4:
            while px > self.p(10.5):
                bounds = self.cv.bbox(item)
                if not bounds or bounds[2]-bounds[0] <= self.p(limit):
                    break
                px -= 1
                self.cv.itemconfigure(item, font=(FAMILY, -px, weight))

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
        debug = self.debug_capture
        if debug is not None and source in ('','地图手动','快捷补记') and num not in QUESTS:
            # 手动确认会清掉开箱上下文。先留住现场，进度保存成功后才写图片。
            sample = debug.snapshot(self,source or '手动标记',num)
        else:
            debug = None
        if num in self.tracker.chests:
            self.tracker.prompts.pop(num,None)
            self.tracker.recent = None
            self.tracker.chest = self.tracker.watch = None
            self.tracker.parts.clear()
            if 'observer' in vars(self) and num in self.observer.candidates:
                self.observer.pending = self.observer.active = None
        self.save(self.done+[num],source=source)
        if debug is not None:
            debug.save(sample)
        if source:
            self.report('已记：'+source,num)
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
        self.release_deferred({num},'手动指定目标')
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
        self.check_picture(None)
        self.stop_location()
        if self.live:
            self.play.stop()
            self.stop_reader()
            self.tracker = Tracker(self.plan.spots,self.report)
            self.scale = self.manual_scale
            self.frame_rect = None
        self.live = False
        self.last_frame = None
        if 'locator' in vars(self):
            self.locator.reset()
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
            self.observer.pass_clear.clear()
            self.observer.pass_position = None
            self.observer.empty.clear()
            self.observer.group_clear.clear()
            self.observer.group_origin = None
            self.observer.group_blocked = False
            self.observer.away.clear()
            self.observer.recovered.clear()
        self.reward_until = 0.0
        self.last_drawn = None

    def live_toggle(self):
        if self.live:
            self.manual(None)
            return
        tips = START_HINT+'\n\n' if self.pad.desktop and self.pad.bindings['键盘']==KEYBOARD else ''
        if not messagebox.askyesno('实时模式有封号风险',tips+
                '国服公平运营声明禁止第三方辅助工具。实时识图可能导致封号。\n\n'
                '开启后会在本机读取前台游戏的小地图、交互、任务栏、完成提示、奖励栏及宝箱附近的画面中央区域，'
                '自动记录匹配到的完成提示。可在设置里找回。默认不保存截图。\n\n仍要开启吗？',
                default='no',parent=self.root):
            return
        self.start_live()

    def start_live(self):
        self.manual(None)
        self.live = True
        # 完整面板会持续绘制地图，提前准备远景，避免第一次拉远时阻塞采样。
        if self.play.mode=='完整面板':
            self.streets = Streets(self.city)
        # 截图定位器已在 manual 中重置，交给工作线程独占，避免同时保留两份地图索引。
        self.worker = LocationWorker(self.gray_city,self.__dict__.pop('locator',None))
        self.report('启动：图像及文字识别' if HAS_TEMPLATES else '启动：仅文字识别')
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
                        self.backup_progress(force=True)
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

    def write_progress(self, items: list[int], *, loading: bool = False) -> None:
        # 只把随箱补上的机关纳入联动撤销，保留独立手标、导入或识别的机关。
        done = set(items)
        pairs = {m for m,b in self.plan.rewards.items() if b in done}
        missing = pairs - done
        linked = (self.linked & pairs) | missing
        if loading and not missing:
            self.linked = linked
            return
        old = set(self.done)
        if loading or old-done or len(done-old)>=2:
            self.backup_progress(force=True)
        elif done!=old and len(old)>=5:
            self.backup_progress()
        # 撤销快捷键按末尾编号找回，保留原顺序和最后一次实际操作。
        confirmed = sorted(missing)+items
        _atomic_write(SAVE,confirmed)
        self.done = confirmed
        if linked!=self.linked:
            _atomic_write(self.linked_path,sorted(linked))
            self.linked = linked

    def save(self, items: list[int], inferred=False, source:str=''):
        old = self.inferred if inferred else self.done
        changed = set(old)^set(items)
        if inferred:
            _atomic_write(AUTO,items)
            self.inferred = items
        else:
            self.write_progress(items)
            if self.legacy_quests:
                tmp = self.extra_path.with_suffix('.tmp')
                tmp.write_text(json.dumps(sorted(self.extra)),'utf8')
                tmp.replace(self.extra_path)
                self.legacy_quests = False
            if set(items).intersection(self.inferred):
                self.save([i for i in self.inferred if i not in items], True)
        self.release_deferred({n for n in self.deferred if not self.can_defer(n)},'进度变化')
        history = [row for row in self.history if row[0] not in changed]
        if source:
            history.extend([n,source,time.strftime('%m-%d %H:%M')] for n in items if n in changed)
        if history!=self.history:
            tmp = self.history_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(history,ensure_ascii=False),'utf8')
            tmp.replace(self.history_path)
            self.history = history

    def restore(self,num:int):
        if num in self.linked:
            num = self.plan.rewards[num]
        if num in self.chest_ids:
            self.restore_chest(num)
        elif num in self.done:
            self.save([n for n in self.done if n!=num])
            self.reset_scan()
            self.tracker.suppressed.add(num)
            self.diagnostics('撤销：已恢复显示',num)
            self.plan.route.clear()
            self.plan.skipped.discard(num)
            self.notice = '已恢复显示'
            self.reward_until = time.monotonic()+3
            self.last_drawn = None

    def restore_chest(self, num:int):
        if num not in self.chest_ids or (num not in self.inferred and num not in self.done):
            return
        keep = self.keep | {num}
        tmp = self.keep_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(sorted(keep)), 'utf8')
        tmp.replace(self.keep_path)
        self.keep = keep
        if num in self.inferred:
            self.save([n for n in self.inferred if n!=num],True)
        if num in self.done:
            mech = self.plan.mechanisms.get(num)
            remove = {num,mech} if mech in self.linked else {num}
            self.save([n for n in self.done if n not in remove])
        self.reset_scan()
        self.diagnostics('撤销：保留宝箱，仍可凭新奖励确认',num)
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
            self.pad.position = snap(frame,e.x_root-dx,e.y_root-dy,int(self.cv['width']))
            self.pad.save()
            self.position(int(self.cv['width']),int(self.cv['height']))

    def drag(self, e):
        if self.anchor:
            self.moved = True
            x,y = e.x_root-self.anchor[0],e.y_root-self.anchor[1]
            if self.ui.floating:
                # 拖动中记住鼠标对应的位置，松开后再由 drop 判断是否吸附。
                self.pad.position = (x/self.root.winfo_screenwidth(),y/self.root.winfo_screenheight())
            width,height = int(self.cv['width']),int(self.cv['height'])
            if self.play.hwnd:
                self.root.geometry(f'{x:+d}{y:+d}')
            else:
                self.origin = (max(0,min(x+width//2,self.root.winfo_screenwidth())),
                               max(0,min(y,self.root.winfo_screenheight()-height-52)))
                self.position(width,height)

    def sync_candidates(self):
        obs = vars(self).get('observer')
        if not (self.tracker.chest and obs and obs.awaiting_reward()):
            return
        ids,start = self.tracker.chest
        if not set(ids).intersection(obs.candidates):
            return
        # 位置在两帧间略有偏移时，两个通道都要排除对方看到的邻箱。
        candidates = tuple(sorted(set(ids).union(obs.candidates)))
        # 图像帧比文字结果先到，刷新起点前先查两次提示之间有没有经过别的箱子。
        first,last = sorted((start,obs.pending[1]))
        if first<last and self.tracker.crossed(candidates,first,last,button=True):
            self.tracker.cancel_chest('未记：图文提示之间经过其他宝箱或锁箱')
            obs.pending = obs.active = None
            return
        obs.candidates = candidates
        if self.tracker.first_part is None and not obs.reward_visible:
            start = last
            obs.pending = obs.pending[0],start
        self.tracker.chest = candidates,start

    def can_defer(self,n: int) -> bool:
        mechanism = self.plan.mechanisms.get(n)
        return (n in self.pass_spots and n not in self.plan.rewards and not INFO.get(n,{}).get('ambiguous')
                and n not in self.done and n not in self.inferred and n not in self.keep
                and (mechanism is None or mechanism in self.done))

    def load_deferred(self) -> None:
        self.deferred.clear()
        if self.deferred_path.is_file():
            saved = set(json.loads(self.deferred_path.read_text('utf8')))
            self.deferred.update(n for n in saved if self.can_defer(n))
            if saved!=self.deferred:
                self.save_deferred()

    def save_deferred(self) -> None:
        tmp = self.deferred_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(sorted(self.deferred)),'utf8')
        tmp.replace(self.deferred_path)
        self.last_drawn = None

    def release_deferred(self,ids: set[int],reason: str) -> None:
        restored = self.deferred.intersection(ids)
        if not restored:
            return
        self.deferred.difference_update(restored)
        self.save_deferred()
        self.diagnostics('恢复延后：'+reason,*sorted(restored))

    def clear_deferred(self) -> None:
        self.release_deferred(self.deferred,'手动清空')
        self.plan.route.clear()
        if 'observer' in vars(self):
            self.observer.pass_clear.clear()

    def pass_near(self,x: float,y: float,radius: float) -> dict[int,float]:
        # 每帧只查覆盖检测圈的格子，相邻点是否已收仍按当前存档判断。
        size = PASS_APPROACH_DIST
        xs = range(math.floor((x-radius)/size),math.floor((x+radius)/size)+1)
        ys = range(math.floor((y-radius)/size),math.floor((y+radius)/size)+1)
        found: dict[int,float] = {}
        for cell in product(xs,ys):
            for n in self.pass_cells.get(cell,()):
                s = self.pass_spots[n]
                d = math.hypot(s.x-x,s.y-y)
                if d<=radius:
                    found[n] = d
        return found

    def pass_offset(self,n: int) -> tuple[float,float]:
        spot = self.pass_spots[n]
        dx,dy = spot.x-self.fix.x,spot.y-self.fix.y
        a = math.radians(self.fix.angle)
        c,s = math.cos(a),math.sin(a)
        return dx*c-dy*s,dx*s+dy*c

    def restore_watched(self) -> set[int]:
        t = self.tracker
        watched = {w.num for w in (t.street_watch,t.festival_watch,t.scene,t.wall) if w}
        if t.lock:
            watched.add(t.lock[0])
        if t.last_event and t.last_event[0] in self.pass_spots:
            watched.add(t.last_event[0])
        if not self.pad.chests:
            watched.difference_update(self.plan.chests)
        if watched and self.deferred:
            self.release_deferred(watched,'识别到交互或目标')
        if 'observer' in vars(self):
            for n in watched:
                self.observer.pass_clear.pop(n,None)
        return watched

    def pass_candidates(self,image: Image.Image,watched: set[int],now: float) -> dict[int,float]:
        obs = self.observer
        recent = self.tracker.recall(now,self.done)
        clear = {}
        for n,d in self.pass_near(self.fix.x,self.fix.y,PASS_APPROACH_DIST).items():
            if d<MIN_PASS_DIST or n in self.deferred or n in watched:
                continue
            s = self.pass_spots[n]
            chest = n in self.chest_ids
            if chest and (not self.pad.chests or not HAS_TEMPLATES or n not in obs.clear_tiles):
                continue
            if not chest and (s.category not in self.plan.selected or (not self.pad.chests and n in self.plan.chests)):
                obs.pass_clear.pop(n,None)
                continue
            if (n==self.plan.pinned or n==recent or n in obs.recovered or not self.can_defer(n)
                    or any(k!=n and k not in self.done and k not in self.inferred for k in self.pass_near(s.x,s.y,12))):
                obs.pass_clear.pop(n,None)
                continue
            # 新类别只比对路面。看不清底图就中断，绝不送进宝箱停步推测或提示识别。
            if not chest and obs.classify(image,self.fix,*self.pass_offset(n),chest=False) not in ('clear','approach'):
                obs.pass_clear.pop(n,None)
                continue
            clear[n] = d
        return clear

    def review_pass(self,image: Image.Image,local: list[tuple],stationary: bool) -> None:
        obs = self.observer
        if not self.live or self.under:
            obs.pass_clear.clear()
            return
        now = time.monotonic()
        if self.deferred and not stationary and self.fix.score>=.45:
            # 远处或弱定位只准恢复，绝不用图标缺失判空。
            for d,n,dx,dy,*_ in local:
                if d>54:
                    break
                if n in self.deferred and (d>35 or self.fix.score<.50) and obs.classify(image,self.fix,dx,dy)=='box':
                    obs.seen_boxes.add(n)
        if self.pad.chests and HAS_TEMPLATES:
            self.release_deferred(obs.seen_boxes,'再次看到图标或交互')
        watched = self.restore_watched()
        t = self.tracker
        if (self.fix.score<.50 or obs.awaiting_reward() or t.lock or t.chest or t.code_exit or t.safe_exit
                or (t.watch and t.watch.started is not None)
                or now-t.last_loot<1.2):
            obs.pass_clear.clear()
            return
        if stationary:
            return
        if self.fix.score<.65:
            # 单帧定位偏弱不计入新位置，也容忍短暂抖动，不立刻清零已攒进度。
            obs.pass_by(self.fix,{},now)
            return
        added = obs.pass_by(self.fix,self.pass_candidates(image,watched,now),now)
        if not added:
            return
        head = self.plan.route[0] if self.plan.route else None
        if head in added:
            self.deferred_head = head
        self.deferred.update(added)
        self.save_deferred()
        self.report('延后：路过小地图未见图标',*sorted(added))
        if head not in added and self.live and self.hud and self.play.mode!='隐藏' and not self.reward_active():
            visible = [n for n in sorted(added) if self.plan.spots[n].category in self.plan.selected]
            if visible:
                code = INFO.get(visible[0],{}).get('id',str(visible[0]))
                self.play.notify(f'顺路跳过空位 {code}' if len(visible)==1 else f'顺路跳过 {len(visible)} 处空位')

    def review_history(self,inferred: list[int],focus: int,visit: int | None) -> list[int]:
        obs = self.observer
        prior = set(self.inferred)
        def eligible(n: int) -> bool:
            return (n not in self.keep and n not in obs.recovered and
                    (n not in self.plan.mechanisms or self.plan.mechanisms[n] in self.done))
        inferred = [n for n in inferred if eligible(n)]
        review = set(inferred)-prior
        if focus and visit and eligible(visit):
            review.add(visit)
        # 慢走也可能在旧逻辑的两像素停步范围内停留一秒以上。但真正停稳看清空地时应允许确认疑似已开。
        walking = {n for n in review if n not in obs.settled and
                   (n in self.deferred or (n in obs.pass_clear and len(obs.pass_clear[n].positions)>=3))}
        if walking:
            inferred = [n for n in inferred if n not in walking]
            review.difference_update(walking)
            if visit in walking:
                visit = None
        recent = self.tracker.recall(time.monotonic(),self.done)
        if recent in review:
            review.discard(recent)
            obs.away.pop(recent,None)
            obs.empty.pop(recent,None)
            inferred = [n for n in inferred if n!=recent or n in prior]
            if visit==recent:
                visit = None
            self.report('保留：刚才出现开箱线索，暂不推测空位',recent)
        if not review or not focus:
            return inferred
        scene = chest_scene(focus,[self.guide.bounds] if self.guide.bounds else [])
        reason = ''
        if self.tracker.lock or self.tracker.chest or (self.tracker.watch and self.tracker.watch.started is not None):
            reason = '保留：正在交互或核对奖励'
        elif scene is None:
            reason = '保留：未取得无遮挡的实景'
        elif glow_visible(scene):
            reason = '保留：实景有疑似光柱'
        if reason:
            self.report(reason,*sorted(review))
            for n in review:
                obs.away.pop(n,None)
                obs.empty.pop(n,None)
            return [n for n in inferred if n in prior]
        if visit in review and visit not in inferred:
            if obs.away.get(visit):
                inferred.append(visit)
                self.report('复核：离开后再次看清空地',visit)
            else:
                obs.away[visit] = False
                self.report('保留：初次短暂停留，等待复核',visit)
        for n in set(inferred)-prior:
            obs.away.pop(n,None)
        return inferred

    def observe(self, image: Image.Image, stationary: bool = False, focus: int = 0):
        previous = self.observer.pending
        if not self.fix:
            self.observer.pass_clear.clear()
        if self.fix:
            ignored = set(self.done)
            local = nearby(self.fix,self.points,set(),False) if self.pad.chests else []
            if stationary and (not local or local[0][0]>PROMPT_RADIUS) and not previous:
                return
            prompt = capture(True,True) if local and local[0][0]<=PROMPT_RADIUS else None
            if stationary:
                self.observer.seen_boxes.clear()
                inferred = self.inferred.copy()
                if prompt is not None and self.fix.score>=.50:
                    self.observer.watch_prompt(local,ignored,prompt,self.fix,time.monotonic(),inferred)
            else:
                inferred = self.observer.update(image,self.fix,ignored,self.inferred,prompt,local=local)
            # 找回的点位只阻止推测隐藏，仍可通过交互和奖励确认。
            inferred = self.review_history(inferred,focus,None if stationary else self.observer.visit)
            if inferred != self.inferred:
                added = sorted(set(inferred)-set(self.inferred))
                removed = sorted(set(self.inferred)-set(inferred))
                if added:
                    self.report('疑似：连续多帧看清空地',*added)
                    self.notice = f'疑似已开 {len(added)} 只'
                    self.reward_until = time.monotonic()+3
                if removed:
                    self.observer.recovered.update(removed)
                    self.report('恢复：再次看到图标或交互',*removed)
                    if not self.plan.pinned:
                        self.plan.route.clear()
                self.save(inferred, True, '图标消失推测')
                self.last_drawn = None
            self.review_pass(image,local,stationary)
        self.check_reward(self.observer.pending != previous)

    def check_reward(self, prompt_visible: bool) -> None:
        # 即使已经走远或小地图被动画遮挡，也要继续检查刚刚交互的箱子。
        if not self.observer.awaiting_reward():
            if self.observer.pending:
                reason = '未记：图像数字复核超时' if self.observer.retry_until else '未记：图像奖励等待超时'
                self.report(reason,*self.observer.candidates)
                self.observer.pending = None
            return
        if self.tracker.lock:
            self.report('未记：正在开锁，忽略普通箱图像奖励',*self.observer.candidates)
            self.observer.pending = self.observer.active = None
            return
        self.sync_candidates()
        if not self.observer.pending:
            return
        if prompt_visible:
            self.tracker.note_candidates(self.observer.candidates,self.observer.pending[1])
        strip = capture(reward=True,wide=True)
        if strip is None:
            self.report('等待：未取得奖励栏图像',*self.observer.candidates)
            return
        num = self.observer.read_reward(strip, prompt_visible)
        if self.debug_capture is not None:
            self.debug_capture.reward(self,strip,prompt_visible,num)
        if num is None and self.observer.pending is None:
            self.tracker.recent = None
        elif prompt_visible and not self.observer.reward_visible:
            self.tracker.remember(self.observer.candidates,time.monotonic(),self.done,prompt=True)
        if num is not None and num not in self.done:
            # 图像匹配和文字识别采用相同的相邻箱限制。
            if (num in self.tracker.suppressed or not self.tracker.unique_chest(num,self.observer.candidates,time.monotonic())
                    or (len(self.observer.candidates)>1 and self.observer.tiers[num]!=1)):
                self.report('未记：已撤销或无法区分相邻宝箱',*self.observer.candidates)
                return
            self.observer.opened_at[num] = time.monotonic()
            self.confirm(num,'开箱奖励')
            self.notice = '奖励已记'
            self.reward_until = time.monotonic() + 3
            self.last_drawn = None

    def on_destroy(self,event):
        if event.widget==self.root:
            self.set_debug_capture(False)
            self.stop_location()
            if self.slide_job is not None:
                self.root.after_cancel(self.slide_job)
                self.slide_job = None
            self.motion.cancel()
            self.play.keys.close()
            self.guide.close()
            self.stop_reader()
            if self.web_panel is not None:
                self.web_panel.stop()
                self.web_panel = None

    def switch_ocr(self):
        self.pad.ocr = 'Windows' if self.pad.ocr=='ONNX' else 'ONNX'
        self.pad.save()
        if self.reader:
            self.reset_scan('中断：切换文字识别',keep_recent=True)
            self.stop_reader()
        self.last_drawn = None
        self.render()

    def stop_reader(self):
        self.last_engine = ''
        if self.reader:
            self.reader.close()
            self.reader = None
        self.next_scan = 0.

    def stop_location(self) -> None:
        self.scan_session += 1
        self.location_context = self.last_location = None
        self.next_frame = 0.
        if self.worker:
            self.worker.clear(close=True)
            self.worker = None

    def keep_open_lock(self,focus: int | None) -> bool:
        if not focus or self.scan_window!=focus or self.under or not self.tracker.lock_valid(time.monotonic(),self.done):
            return False
        try:
            return gui.GetForegroundWindow()==focus and game_window(focus,gui) and not gui.IsIconic(focus)
        except gui.error:
            return False

    def reset_scan(self, reason='中断：切换窗口或识别状态', *, keep_recent: bool = False,
                   interrupted_window: int | None = None):
        keep_lock = self.keep_open_lock(interrupted_window)
        self.scan_session += 1
        self.location_context = self.last_location = self.last_frame = None
        self.next_frame = 0.
        if self.worker:
            self.worker.clear()
        self.deferred_head = None
        self.fast_target = None
        if self.reader and hasattr(self.reader, 'clear_cache'):
            self.reader.clear_cache()
        self.tracker.cancel_chest(reason,keep_recent=keep_recent)
        if keep_lock:
            self.report('等待：前台定位暂时中断，保留开锁交互',self.tracker.lock[0])
        else:
            self.scan_window = None
            self.tracker.cancel_lock(reason)
        self.tracker.reset(keep_recent=keep_recent,keep_lock=keep_lock)
        if 'observer' in vars(self):
            if self.observer.pending:
                self.report(reason,*self.observer.candidates)
            self.observer.active = self.observer.pending = None
            self.observer.pass_clear.clear()
            self.observer.pass_position = None
            self.observer.empty.clear()
            self.observer.group_clear.clear()
            self.observer.group_origin = None
            self.observer.away.clear()

    def read_tasks(self,focus):
        if self.scan_window and self.scan_window!=focus:
            self.reset_scan('中断：切换游戏窗口')
        self.scan_window = focus
        self.reader_until = time.monotonic()+120
        if not self.reader:
            self.reader = Reader(self.pad.ocr)
        reader = self.reader
        now = time.monotonic()
        if not reader.results.empty():
            regions,(at,window,session,fix,under,tier,effect) = reader.results.get_nowait()
            if gui.GetForegroundWindow()!=focus:
                self.reset_scan('中断：游戏已切出',keep_recent=True)
                self.report('丢弃：游戏已切出')
                return
            if session!=self.scan_session:
                # 过期结果属于重置前的那一轮，不能再清空当前等待中的开锁。
                self.report('丢弃：重置前的文字识别结果')
            elif window!=focus or under!=self.under:
                self.tracker.reset(keep_recent=True)
                self.report('丢弃：识别窗口变化' if window!=focus else '丢弃：识别楼层变化')
            elif now-at>=1.5:
                n = self.tracker.late_chest(regions,fix,at,now,tier) if self.pad.chests and not under and fix else None
                if n is not None and n not in self.done:
                    self.record_event(n,'开箱延迟奖励复核')
                elif not under and fix and tier is None and self.tracker.street_watch:
                    event = self.tracker.late_street(regions,fix,self.fix,at,now,set(self.done))
                    if event:
                        self.record_event(*event)
                else:
                    engine = getattr(reader,'engine','') or self.pad.ocr
                    self.report(f'丢弃：文字识别耗时过长（{engine} {round((now-at)*1000)}ms）')
            else:
                self.apply_text(regions,fix,under,at,tier,effect)
        engine = getattr(reader,'engine','')
        if engine and self.last_engine!=engine:
            source = '自动回退至' if engine!=self.pad.ocr else '使用'
            self.report('识别：'+source+('内置离线识别' if engine=='ONNX' else 'Windows 识别'))
            if hasattr(reader,'parcel_ready'):
                self.report('识别：已启用包裹单行复核' if reader.parcel_ready else '识别：包裹单行复核不可用')
            self.last_engine = engine
        if reader.failed:
            self.ui.environment_tip('OCR')
        if not reader.busy and not reader.failed:
            self.schedule_scan(focus,now)

    def schedule_scan(self,focus: int,now: float) -> None:
        street = self.tracker.near_street(self.fix,self.under)
        wall = self.tracker.near_puzzle('墙壁上的游戏',self.fix,self.under)
        scene = self.tracker.near_puzzle(None,self.fix,self.under)
        lock,ids,festival = None,(),None
        if self.pad.chests and not self.under:
            lock = self.tracker.near_lock(self.fix,False)
            ids = self.tracker.reward_ids(self.fix)
            festival = self.tracker.near_festival(self.fix,False)
        target = next((n for n in (street,wall,scene,lock,*ids,festival) if n is not None and n not in self.done
                       and n not in self.tracker.suppressed),None)
        if target is None and street is None:
            ahead = self.tracker.near_street(self.fix,self.under,approach=True)
            if ahead is not None and ahead not in self.done and ahead not in self.tracker.suppressed:
                target = ahead
        # 刚走进交互范围时不要继续等上一轮的慢速间隔。
        entered = target is not None and self.fast_target!=target
        self.fast_target = target
        if not entered and now<self.next_scan:
            return
        street_scan = bool(target in (street,wall) and target is not None or self.tracker.wall or self.tracker.street_watch)
        self.scan_regions(focus,now,street_scan,lock,ids)

    def ocr_skip(self,lock: int | None,ids: tuple[int,...]) -> tuple[int,...]:
        t,fix = self.tracker,self.fix
        if self.under or not fix or fix.score<.60 or t.current or t.last_goal or t.last_event:
            return ()
        if (t.wall or t.scene or self.fast_target in t.puzzles or self.fast_target in t.festivals
                or t.street_watch or t.package_entry):
            return ()
        boxes = ids + (t.chest[0] if t.chest else ()) + (t.watch.ids if t.watch else ())
        locked = lock is not None or t.lock is not None
        if not boxes and not locked:
            return ()
        if any(t.chests[n].category not in ('基础','精工') for n in boxes):
            return ()
        # 解谜完成横幅能在 15 像素内生效，精工箱还可能和电网重合。不能只看首个目标。
        for spot in self.ocr_neighbors:
            if math.hypot(spot.x-fix.x,spot.y-fix.y)>15:
                continue
            if spot.category not in ('保险箱','密码箱'):
                return ()
            locked = True
        # 流言按实际范围判断，差事和轶闻还可能在后续步骤的位置完成。
        if any(close_enough(n,fix,step) for n,q in QUESTS.items()
               for step in range(len(q.get('ranges',())) or 1)):
            return ()
        return (0,) if locked else (0,1)

    def scan_regions(self,focus: int,now: float,street_scan: bool,lock: int | None,ids: tuple[int,...]) -> None:
        self.guide.guard_banner(bool(street_scan or lock is not None or ids))
        covers = [self.guide.bounds] if self.guide.bounds else []
        if self.play.frame in (None,'完整面板') and self.root.winfo_ismapped():
            x,y = self.root.winfo_rootx(),self.root.winfo_rooty()
            covers.append((x,y,x+self.root.winfo_width(),y+self.root.winfo_height()))
        scan_buttons = street_scan
        watch = self.tracker.watch
        offset = self.pad.chests and not self.under and watch and watch.offset
        if self.pad.chests and not self.under:
            scan_buttons = street_scan or bool(self.tracker.lock or self.tracker.chest or (watch and not offset) or (lock and lock not in self.done)
                                or any(n not in self.done for n in ids))
            if scan_buttons and not (self.tracker.lock or self.tracker.chest) and (ids or lock):
                self.report('扫描：附近有交互目标',*ids,*((lock,) if lock else ()))
        waiting = (street_scan or self.fast_target is not None or self.tracker.scene or self.tracker.chest
                   or self.tracker.last_event or (self.tracker.lock and self.tracker.parts)
                   or (self.tracker.watch and (self.tracker.watch.clean<2 or self.tracker.watch.started is not None)))
        self.next_scan = now+(.16 if waiting else .22 if scan_buttons else .30)
        skip = self.ocr_skip(lock,ids) if scan_buttons and not street_scan else ()
        if skip:
            parts = task_regions(covers,True,skip=skip)
        else:
            parts = task_regions(covers,True) if scan_buttons else task_regions(covers)
        if parts and gui.GetForegroundWindow()==focus:
            tier,effect,strip = None,False,None
            if HAS_TEMPLATES and scan_buttons and not lock and (ids or (watch and not offset) or self.tracker.chest):
                # 防止区域采完后切换窗口，将其他画面的数字串到本次结果中。
                window = game()
                strip = capture(reward=True) if window and window[0]==focus else None
                tier = strip_tier(strip) if strip is not None else None
                if tier is None:
                    tier = strip_tier(parts[2])
                if tier is not None:
                    effect = opening_effect(chest_scene(focus,covers))
            elif HAS_TEMPLATES and (offset or self.fast_target in self.tracker.festivals):
                tier = strip_tier(parts[2])
            meta = (now,focus,self.scan_session,self.fix,self.under,tier,effect)
            if self.debug_capture is not None:
                trace = self.debug_capture.scan(self,parts,strip,meta,lock,ids)
                self.reader.submit(parts,meta,trace)
            else:
                self.reader.submit(parts,meta)
        elif scan_buttons:
            self.report('丢弃：游戏已切出' if gui.GetForegroundWindow()!=focus else '丢弃：未取得交互区画面')

    def apply_text(self,regions,fix,under,at,tier=None,effect=False):
        prior = self.tracker.current,self.tracker.step
        self.sync_candidates()
        event = self.tracker.feed(regions,fix,under,at,set(self.done),tier,effect)
        if self.tracker.chest:
            self.release_deferred(set(self.tracker.chest[0]),'识别到开箱文字')
        if self.live and not under:
            self.restore_watched()
        if prior!=(self.tracker.current,self.tracker.step):
            self.last_drawn = None
        if event and (self.pad.chests or event[0] not in self.plan.chests):
            self.record_event(*event)

    def record_event(self,n: int,source: str) -> None:
        if self.pad.chests and n in self.plan.rewards and self.plan.rewards[n] not in self.done:
            return
        self.notice = '奖励已记' if n in self.tracker.chests else self.plan.spots[n].category+'已记'
        self.reward_until = time.monotonic()+3
        self.confirm(n,source)
        self.last_drawn = None

    def remind_recovery(self,now: float):
        item = self.tracker.recent
        if not item or item.reminded or not item.paid or now-item.at<1.6:
            return
        n = self.play.recover_target(now)
        if n is None or self.play.hint or self.reward_active() or self.play.mode=='隐藏':
            return
        item.reminded = True
        key = INFO[n]['id']
        self.report('待核对：新奖励未能自动确认',n)
        tip = '可补记' if self.ui.shortcut_hint('recover') else '待核对'
        self.play.notify(f'{key} · {tip}')
        self.last_drawn = None

    def track_chests(self, image: Image.Image, focus: int, stationary: bool = False) -> None:
        if self.under:
            return
        now = time.monotonic()
        self.tracker.record_position(self.fix,now)
        if not self.pad.chests or not HAS_TEMPLATES:
            if self.fix:
                self.review_pass(image,[],stationary)
            elif 'observer' in vars(self):
                self.observer.pass_clear.clear()
            return
        obs = self.observer
        if obs.pending and self.tracker.crossed(obs.candidates,obs.pending[1],now,button=True):
            self.report('未记：图像交互期间经过其他宝箱或锁箱',*obs.candidates)
            obs.pending = obs.active = None
            self.tracker.recent = None
        self.observe(image,stationary,focus if not stationary else 0)

    def process_frame(self, image: Image.Image, focus: int) -> None:
        frame = LocationFrame(image,(self.scan_session,focus,self.under),time.monotonic(),self.pad.motion_predict)
        frame.pixels = image.tobytes()
        previous = self.locator.last
        if frame.pixels==self.last_frame and (self.fix or self.locator.candidate):
            self.locator.stop_motion()
            frame.fix = self.fix
        else:
            frame.fix = self.locator.track(image)
        frame.reviewing = self.locator.candidate is not None
        self.apply_location(frame,previous)

    def apply_location(self, frame: LocationFrame, previous: Fix | None) -> None:
        image,focus = frame.image,frame.context[1]
        # 连续相同的小地图不累计开箱证据，角色站着不动时也不把旧画面当作新位置。
        if frame.pixels==self.last_frame and (self.fix or frame.reviewing):
            now = time.monotonic()
            if self.observer.active and not self.observer.awaiting_reward() and now-self.observer.active[2]>1.6:
                self.observer.active = None
            if now-self.frame_time >= .4:
                self.observer.empty.clear()
                self.observer.group_clear.clear()
                self.observer.group_origin = None
            self.track_chests(image,focus,stationary=True)
            self.read_tasks(focus)
            return
        self.fix = frame.fix
        if previous and self.fix and math.hypot(previous.x-self.fix.x,previous.y-self.fix.y)>24:
            self.reset_scan('中断：位置大幅变化')
        self.last_frame,self.frame_time = frame.pixels,frame.at
        self.last_location = self.fix or previous
        self.status = '复核位置' if frame.reviewing else '已定位' if self.fix else '未匹配'
        if self.under and self.fix:
            self.entry_fix = self.fix
        else:
            self.track_chests(image,focus)
        self.read_tasks(focus)

    def poll_location(self, focus: int, image: Image.Image | None) -> bool:
        context = self.scan_session,focus,self.under
        if self.location_context and self.location_context!=context:
            self.reset_scan()
            context = self.scan_session,focus,self.under
        if image is not None:
            self.location_context = context
            self.worker.submit(LocationFrame(image,context,time.monotonic(),self.pad.motion_predict))
        result = self.worker.take()
        if not result or result.context!=context or gui.GetForegroundWindow()!=focus:
            return False
        if result.error:
            raise result.error
        # 过期位置不能和此刻的奖励、交互提示拼接。
        if time.monotonic()-result.at>.4:
            self.reset_scan('中断：定位结果过期',interrupted_window=focus)
            self.fix,self.status = None,'未匹配'
            return False
        self.apply_location(result,self.last_location)
        self.check_picture(result.image)
        return True

    def check_picture(self, image: Image.Image | None) -> None:
        problem = capture_problem(image) if image is not None and not self.fix else ''
        if problem and problem==self.bad_frame:
            self.bad_count += 1
        else:
            self.bad_frame = problem
            self.bad_count = int(bool(problem))
        if self.bad_count==8:
            self.ui.environment_tip(problem)

    def tick(self):
        self.tick_job = None
        if not self.live:
            return
        image = None
        active = None
        focus = None
        try:
            focus = gui.GetForegroundWindow()
            waiting = self.worker and self.location_context==(self.scan_session,focus,self.under) and time.monotonic()<self.next_frame
            if not waiting:
                image = capture()
            if (waiting or image is not None) and focus==gui.GetForegroundWindow() and game_window(focus,gui):
                active = focus
                if not waiting:
                    x,y,w,h = hud_bounds(focus,*gui.GetClientRect(focus)[2:])
                    self.dock(*gui.ClientToScreen(focus,(x,y)),w,h)
                    self.next_frame = time.monotonic()+.08
                if self.worker:
                    updated = self.poll_location(focus,image)
                    if not updated and waiting and self.location_context:
                        self.tick_job = self.root.after(12,self.tick)
                        return
                    if not updated and self.status in ('手动地图','等待游戏','已暂停','截取失败'):
                        self.status = '定位中'
                else:
                    self.process_frame(image,focus)
            else:
                image = None
                self.status = '已暂停' if self.fix else '等待游戏'
        except Exception as exc:
            self.fix, self.status = None, '截取失败'
            self.problem = str(exc)[:28]
        if not self.worker or not active:
            self.check_picture(image if active else None)
        self.finish_tick(active,focus)

    def finish_tick(self, active: int | None, focus: int | None = None) -> None:
        self.play.focus(active)
        self.play.expire()
        self.play.update_area(time.monotonic())
        if active and self.status!='截取失败':
            self.remind_recovery(time.monotonic())
        if self.minimized and not gui.IsIconic(self.play.panel()):
            self.minimized = False
            self.last_drawn = None
        if not active or self.status=='截取失败':
            self.last_frame = None
            self.reset_scan(keep_recent=True,interrupted_window=focus)
            if 'locator' in vars(self):
                self.locator.reset()
            if self.reader and time.monotonic()>=self.reader_until:
                self.stop_reader()
        if self.status != '已定位' or self.under:
            if self.under or not self.observer.awaiting_reward():
                self.observer.active = None
            self.observer.pass_clear.clear()
            self.observer.pass_position = None
            self.observer.empty.clear()
            self.observer.group_clear.clear()
            self.observer.group_origin = None
            self.observer.group_blocked = False
        if self.under:
            self.tracker.cancel_chest('中断：切换地下')
            self.tracker.cancel_lock('中断：切换地下')
            self.tracker.watch = None
            self.tracker.positions.clear()
            self.tracker.prompts.clear()
            self.observer.pending = None
            if self.fix is None and self.entry_fix:
                self.fix,self.status = self.entry_fix,'入口参考'
        key = (self.status,self.reward_active(),self.observer.group_blocked,self.last_engine,bool(self.reader and self.reader.failed),
               self.play.locating(),bool(self.fix and self.fix.score>=.55),
               (self.fix.x, self.fix.y, self.fix.angle) if self.fix else None)
        if key != self.last_drawn:
            self.render()
            self.last_drawn = key
        elif self.play.approach:
            self.update_guide()
        delay = 40 if self.guide.job is not None else 12 if self.worker and active and self.status!='截取失败' else 80 if self.status=='已定位' else 300
        self.tick_job = self.root.after(delay,self.tick)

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
        source = self.motion.before(navigate)
        self.motion.cancel()
        self.draw_content()
        self.motion.present(navigate,source)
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
        if not self.chests_visible:
            hidden.update(self.plan.chests)
        if self.filtering:
            hidden.update(self.inferred)
        hidden.update(self.respawns.hidden_ids())
        self.boxes = self.plan.targets(self.fix,hidden,self.under,self.deferred_head,
                                       chests=self.chests_visible) if self.fix else []
        if self.deferred_head is not None:
            if (self.boxes and self.boxes[0][1]!=self.deferred_head and self.deferred_head in self.deferred
                    and self.live and self.hud and self.play.mode!='隐藏' and not self.reward_active()):
                self.play.notify('未见图标，已先跳过')
            self.deferred_head = None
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
        if self.web_panel is not None and getattr(self.web_panel, 'auto_exit', False) and not self.root.winfo_viewable():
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
        if self.play.peek=='area' and self.play.area_blocked():
            self.play.collapse()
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
        if peek=='area':
            self.guide.show(self.play.area_note,0,0)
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
            diff = compact_elevation(relative(self.atlas.reference,n))
            if diff:
                text += ' ' + diff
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

    def deferred_markers(self,view: View) -> None:
        if not self.deferred or self.under:
            return
        for n in self.deferred-self.plan.skipped:
            if self.plan.spots[n].category not in self.plan.selected or (not self.chests_visible and n in self.plan.chests):
                continue
            pos = view.project(*self.pass_offset(n))
            if pos and pos[1]>=104:
                x,y = pos
                if n not in self.plan.route:
                    self.cv.create_oval(*map(self.p,(x-4,y-4,x+4,y+4)),outline=self.plan.spots[n].color,width=2)
                self.ui.area(x-7,y-7,14,14,lambda num=n:self.choose(num),radius=7)

    def markers(self, view: View):
        pins, used = [], [(137,190)]
        dark_rim = '#111114'
        gold_pin = '#f0cc7c'
        silver_pin = '#f4f4f5'
        self.deferred_markers(view)
        self.pair_link(view)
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

    def pair_link(self, view: View) -> None:
        if not self.boxes or not self.fix:
            return
        head = self.boxes[0][1]
        partner = self.plan.mechanisms.get(head)
        if partner is None:
            partner = self.plan.rewards.get(head)
        if partner is None or partner in self.done or partner not in self.plan.spots:
            return
        a, b = self.plan.spots[head], self.plan.spots[partner]
        if a.underground != self.under or b.underground != self.under:
            return
        c, s = math.cos(math.radians(self.fix.angle)), math.sin(math.radians(self.fix.angle))
        pts = []
        for pt in (a, b):
            dx, dy = pt.x - self.fix.x, pt.y - self.fix.y
            pos = view.project(dx * c - dy * s, dx * s + dy * c)
            if pos is None or pos[1] < 104:
                return
            pts.append(pos)
        self.cv.create_line(*map(self.p, (*pts[0], *pts[1])), fill='#111114', width=self.p(3.6), dash=(4, 3))
        self.cv.create_line(*map(self.p, (*pts[0], *pts[1])), fill='#e4abff', width=self.p(2), dash=(4, 3))
        if partner not in self.plan.merged_mechanisms(self.chests_visible):
            px, py = pts[1]
            self.cv.create_oval(*map(self.p, (px - 5, py - 5, px + 5, py + 5)), outline='#e4abff', width=self.p(1.6))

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
        app = Radar(root,auto_exit='--classic' not in sys.argv)
        wait_for_desktop()
        if '--classic' in sys.argv:
            show_desktop(root)
        else:
            root.after(40, lambda: app.open_web_ui(launch_browser=True, auto_exit=True))
        root.mainloop()
        if app.restart:
            if FROZEN:
                data_lock.close()
            command = [sys.executable] if FROZEN else [sys.executable,'-B','-X','utf8',str(ROOT/'radar.pyw'),'--library']
            subprocess.Popen(command,creationflags=subprocess.CREATE_NO_WINDOW)
    except Exception as err:
        messagebox.showerror('寻宝雷达', str(err))
        raise
