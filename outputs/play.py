"""全屏游戏在前台时的快捷操作和临时卡片。"""
import ctypes
from ctypes import wintypes as wt
import math
from navigation import METRES
from atlas_data import ENTRIES, INFO
from capture import game_window
import time
import win32con as wc
import win32gui as gui
from guide import PASS_THROUGH
from gamepad import BUTTONS, HOLD
from hotkeys import Hotkeys

AREA_SECONDS = 3.8

user32 = ctypes.windll.user32
user32.GetWindowThreadProcessId.argtypes = (wt.HWND,ctypes.POINTER(wt.DWORD))
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.AllowSetForegroundWindow.argtypes = (wt.DWORD,)
user32.AllowSetForegroundWindow.restype = wt.BOOL
user32.AttachThreadInput.argtypes = (wt.DWORD,wt.DWORD,wt.BOOL)
user32.AttachThreadInput.restype = wt.BOOL


def window_owner(hwnd: int) -> tuple[int,int]:
    pid = wt.DWORD()
    tid = user32.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) if hwnd else 0
    return tid,pid.value


def try_window(fn,*args):
    try:
        return fn(*args)
    except (gui.error,OSError):
        return False


class Play:
    def __init__(self,r):
        self.r = r
        self.hwnd = self.job = self.peek = None
        self.mode = r.pad.mode
        self.until = 0.
        self.peek_total = 0.
        self.approach: tuple[int,float] | None = None
        self.previewed: set[int] = set()
        self.helped: set[int] = set()
        self.search = self.help_target = None
        self.zone = self.arriving = ''
        self.arrived_at = 0.
        self.area_progress = ((0, 0), (0, 0))
        self.scene_id = None
        self.scene_entry = ''
        self.quest_shown = None
        self.frame = None
        self.hint = ''
        self.key_hint = ''
        self.reconnect = 0.
        self.pending_game = None
        self.pending_until = 0.
        self.locate_until = 0.
        self.target = None
        self.switching = False
        self.device = '手柄'
        self.device_explicit = False
        self.nav_mask = None
        self._last_hud_pulse = 0.
        self.keys = Hotkeys(r)

    def active_device(self) -> str:
        if self.device_explicit:
            return self.device
        pad = self.r.pad
        has_km = pad.desktop and any(any(t.values()) for t in pad.bindings.values())
        if pad.device.port is None and has_km:
            return '键鼠'
        return self.device

    def hold_progress(self, now: float | None = None) -> tuple[float, bool]:
        t = time.monotonic() if now is None else now
        pad = self.r.pad
        if pad.action in ('mark', 'undo', 'recover') and pad.started > 0:
            return max(0.0, min(1.0, (t - pad.started) / HOLD)), pad.action == 'mark'
        pending = self.keys.pending
        if pending and pending[0] in ('mark', 'undo', 'recover') and pending[1] is not None:
            return max(0.0, min(1.0, (t - pending[2]) / HOLD)), pending[0] == 'mark'
        return 0.0, False

    def peek_remaining(self, now: float | None = None) -> float | None:
        if not self.peek or self.peek_total <= 0 or self.until <= 0:
            return None
        t = time.monotonic() if now is None else now
        return max(0.0, min(1.0, (self.until - t) / self.peek_total))

    def collapse(self) -> None:
        self.peek = None
        self.until = self.peek_total = 0.
        self.r.last_drawn = None

    def locating(self) -> bool:
        return self.r.live and not self.r.fix and time.monotonic()<self.locate_until

    def poll_start(self):
        if self.job is None:
            self.job = self.r.root.after(30,self.poll)

    def focus(self,hwnd):
        if hwnd==self.hwnd:
            return
        if not hwnd and self.hwnd and not self.target and self.in_web_panel():
            self.target = self.hwnd
        self.keys.watch_menu()
        self.r.motion.cancel()
        self.r.guide.hide()
        self.hwnd = hwnd
        if not hwnd:
            self.r.tracker.current = self.r.tracker.step = self.r.tracker.last_goal = None
        self.locate_until = time.monotonic()+3 if hwnd else 0.
        if hwnd and self.r.live:
            self.target = None
            self.r.ui.selection = None
            self.keys.reset()
            self.nav_mask = None
            self.r.ui.return_bar()
            self.r.ui.expanded = False
        self.hint = self.key_hint = ''
        self.peek = self.approach = self.scene_id = None
        self.peek_total = 0.
        self.search = self.help_target = None
        self.arriving = ''
        self.r.pad.record(None)
        self.r.pad.reset()
        self.r.last_drawn = None

    def stop(self):
        if self.job is not None:
            self.r.root.after_cancel(self.job)
            self.job = None
        self.focus(None)
        self.previewed.clear()
        self.helped.clear()
        self.zone = ''
        self.quest_shown = None
        self.target = self.pending_game = None
        self.switching = False
        self.keys.watch_menu()
        self.keys.register(0)
        self.keys.reset()
        self.r.pad.reset()
        self.mode = self.r.pad.mode
        self.window(None)

    def tk_panel(self) -> int:
        return gui.GetParent(self.r.root.winfo_id())

    def panel(self) -> int:
        wp = getattr(self.r, 'web_panel', None)
        if wp is not None and getattr(wp, 'auto_exit', False):
            hwnd = wp.find_window()
            if hwnd:
                return hwnd
        return self.tk_panel()

    def in_web_panel(self) -> bool:
        panel = self.panel()
        return panel!=self.tk_panel() and gui.GetForegroundWindow()==panel

    def toggle(self):
        r = self.r
        current = gui.GetForegroundWindow()
        if r.pad.edit or r.pad.listening or not r.live:
            return
        if self.target and current==self.panel():
            self.resume()
            return
        if not self.hwnd or current!=self.hwnd:
            return
        dest = self.panel()
        if getattr(self.r.web_panel,'auto_exit',False) and dest==self.tk_panel():
            self.menu_hint()
            return
        self.switch_focus(current,dest)

    def open_menu(self,game:int):
        r = self.r
        if self.pending_game and r.notice.startswith('菜单未打开'):
            r.reward_until = 0.
        self.pending_game = None
        self.target = game
        self.focus(None)
        self.nav_mask = None
        r.status = '已暂停' if r.fix else '等待游戏'
        r.reset_scan(keep_recent=True)
        r.last_frame = None
        if self.panel() != self.tk_panel():
            r.render()
            return
        r.ui.return_bar()
        r.ui.expanded = True
        r.slide(from_game=True)
        r.render()
        r.root.update_idletasks()
        r.cv.focus_set()
        r.ui.select_first()

    def accept_pending(self):
        if not self.pending_game:
            return
        fg = gui.GetForegroundWindow()
        if time.monotonic()>=self.pending_until or fg not in (0,self.pending_game,self.panel()):
            self.pending_game = None
            self.r.last_drawn = None
            self.r.render()
        elif fg==self.panel():
            self.open_menu(self.pending_game)

    def request_bar(self):
        r = self.r
        width,height = r.p(242),r.p(40)
        r.cv.configure(width=width,height=height,bg=r.ui.KEY)
        r.position(width,height)
        r.ui.tile(0,0,242,40,'#121215',20,outline='#34343c',bottom='#09090b',glint=(255,255,255,34))
        r.label(121,20,'点击进入菜单   ·   或按 Alt+Tab',12.5,'#f4f4f5','center',True)
        r.ui.area(0,0,242,40,self.accept_pending,radius=20)
        self.window(None)

    def allow_return(self, dest: int = 0) -> int:
        panel = self.panel()
        if not dest:
            if gui.GetForegroundWindow()!=panel:
                return 0
            dest = self.target or panel
        tid,pid = window_owner(dest)
        if not pid and dest==panel and panel!=self.tk_panel():
            get_pid = getattr(self.r.web_panel,'window_pid',None)
            pid = get_pid() if get_pid else 0
        if pid and 0<pid<0xffffffff:
            try_window(user32.AllowSetForegroundWindow,pid)
        return tid

    def activate(self,hwnd:int):
        if not hwnd or not gui.IsWindow(hwnd):
            return
        fg = gui.GetForegroundWindow()
        cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        fg_tid,_ = window_owner(fg)
        dst_tid = self.allow_return(hwnd)
        attached = []
        try:
            for tid in (fg_tid,dst_tid):
                if tid and tid!=cur_tid and tid not in attached and try_window(user32.AttachThreadInput,tid,cur_tid,True):
                    attached.append(tid)
            if gui.GetForegroundWindow() not in (0,fg,hwnd):
                return
            show = wc.SW_RESTORE if try_window(gui.IsIconic,hwnd) else wc.SW_SHOW
            try_window(gui.ShowWindow,hwnd,show)
            try_window(gui.BringWindowToTop,hwnd)
            try_window(gui.SetForegroundWindow,hwnd)
        finally:
            for tid in reversed(attached):
                try_window(user32.AttachThreadInput,tid,cur_tid,False)

    def menu_hint(self) -> None:
        self.pending_game = self.peek = None
        self.pending_until = 0.
        self.notify('请按 Alt+Tab 切出菜单')
        self.r.update_guide()

    def resume(self):
        r = self.r
        hwnd = self.target or self.hwnd
        if not hwnd:
            return
        if not (gui.IsWindow(hwnd) and game_window(hwnd)):
            self.target = None
            r.ui.return_bar()
            r.render()
            return
        panel_hwnd = self.panel()
        fg = gui.GetForegroundWindow()
        if fg != panel_hwnd:
            # 已由用户切回游戏时只同步状态，不从第三方窗口抢焦点。
            if fg==hwnd:
                self.focus(hwnd)
                self.window('精简')
                r.frame_rect = None
            return
        self.switch_focus(panel_hwnd,hwnd)

    def switch_focus(self,source:int,dest:int):
        r = self.r
        if self.switching or gui.GetForegroundWindow()!=source:
            return
        self.switching = True
        ticking = r.tick_job is not None or dest==self.target
        if r.tick_job is not None:
            r.root.after_cancel(r.tick_job)
        self.activate(dest)
        deadline = time.monotonic()+.22

        def finish():
            # 跨进程切换时前台可能暂时为空。只核对结果，不重复抢焦点。
            foreground = gui.GetForegroundWindow()
            if foreground in (0,source) and time.monotonic()<deadline:
                r.tick_job = r.root.after(12,finish)
                return
            self.switching = False
            r.tick_job = r.root.after(30,r.tick) if ticking else None
            if foreground==dest:
                r.report('菜单：已展开' if dest==self.panel() else '菜单：已回游戏')
                if dest==self.panel():
                    self.open_menu(source)
                else:
                    self.focus(dest)
                    self.window('精简')
                    r.frame_rect = None
            elif foreground in (0,source) and source==self.hwnd:
                r.report('菜单：未获得焦点，请按 Alt+Tab')
                if dest!=self.tk_panel():
                    self.menu_hint()
                    return
                self.pending_game = source
                self.pending_until = time.monotonic()+6
                self.peek = None
                self.notify('菜单未打开 · 请按 Alt+Tab')
                r.render()
            elif foreground==source:
                r.report('菜单：未能回游戏，请按 Alt+Tab')
                self.notify('请用 Alt+Tab 切换')
                r.ui.return_bar()
                r.render()

        finish()

    def read_pad(self) -> int|None:
        r = self.r
        if not r.pad.enabled and r.ui.page!='手柄':
            return None
        now = time.monotonic()
        if now<self.reconnect:
            return None
        mask = r.pad.device.read()
        if mask is None:
            self.reconnect = now+.35
        return mask

    def poll(self):
        r = self.r
        self.job = None
        if not r.live and not r.ui.expanded and r.ui.page!='手柄':
            return
        delay = 100
        try:
            if self.switching:
                delay = 16
                return
            r.guide.pointer()
            if self.switching:
                delay = 16
                return
            if self.pending_game:
                self.accept_pending()
            fg = gui.GetForegroundWindow()
            panel = fg==self.panel()
            game = bool(self.hwnd and fg==self.hwnd)
            self.keys.poll(game,panel)
            if self.switching or gui.GetForegroundWindow()!=fg:
                return
            if panel or game:
                mask = self.read_pad()
                if panel:
                    self.menu_input(mask)
                else:
                    now = time.monotonic()
                    self.check(mask,now)
                    # 长按进度环（60fps）与展开倒计时细线（~8fps）由前台轮询按需刷新，静止零开销
                    if r.guide.bounds and not r.guide.job:
                        hold_f, _ = self.hold_progress(now)
                        rem = self.peek_remaining(now)
                        if hold_f > 0.01 or (rem is not None and now - self._last_hud_pulse >= 0.12):
                            self._last_hud_pulse = now
                            r.guide.present()
                delay = 16 if r.pad.desktop and (r.pad.listening or any(r.pad.bindings['鼠标'].values())
                           or any(r.pad.bindings['键盘'].values())) else 25 if mask is not None or r.guide.bounds else 350
            else:
                self.nav_mask = None
                r.pad.reset()
        finally:
            self.job = r.root.after(delay,self.poll)

    def menu_input(self,mask:int|None):
        r,pad = self.r,self.r.pad
        old = pad.mask
        if r.ui.page=='手柄' and r.ui.input_tab=='手柄':
            pad.listen(mask)
            if old!=mask:
                r.render()
        if pad.edit or pad.listening or mask is None or not pad.enabled:
            self.nav_mask = None
            return
        if not mask:
            nav,self.nav_mask = self.nav_mask,0
            if nav:
                if nav==pad.keys['menu'] and self.target:
                    self.resume()
                    return
                key = {1:'↑',2:'↓',4:'←',8:'→',BUTTONS['A']:'ok',BUTTONS['B']:'back'}.get(nav)
                if key:
                    r.ui.navigate(key)
        elif self.nav_mask is not None:
            self.nav_mask |= mask

    def targets(self):
        r = self.r
        first = r.boxes[0][1] if r.boxes and r.status=='已定位' and r.fix and r.fix.score>=.5 else None
        if self.peek=='quest':
            first = None  # 攻略与路线首站可以不同，不能把首站误标成已收。
        return first,r.done[-1] if r.done else None

    def recover_target(self,now:float) -> int|None:
        r = self.r
        if r.live and r.pad.chests and not r.under:
            return r.tracker.recall(now,r.done)
        return None

    def recover_hint(self,n:int|None) -> str:
        if n is None:
            return '暂无可补记的宝箱'
        return '按住补记 · '+self.r.plan.spots[n].category+' '+INFO[n]['id']

    def check(self,mask:int|None,now:float):
        r = self.r
        first,last = self.targets()
        action = r.pad.feed(mask,now,first,last,self.recover_target(now))
        hint = ''
        if r.pad.action=='recover':
            hint = self.recover_hint(r.pad.target)
        elif r.pad.action in ('mark','undo'):
            n = r.pad.target
            verb = '标记' if r.pad.action=='mark' else '撤销'
            if n in r.plan.spots:
                hint = f'继续按住{verb} · {r.plan.spots[n].name[:8]}'
        if not hint and self.key_hint:
            hint = self.key_hint
        change = self.hint!=hint
        self.hint = hint
        if action:
            if self.hwnd!=gui.GetForegroundWindow():
                return
            self.execute(action,first,last,now)
        elif change:
            r.update_guide()

    def execute(self,action,first,last,now,device='手柄'):
        r = self.r
        self.device = device
        self.device_explicit = True
        if self.peek=='area':
            self.collapse()
        if action=='menu':
            self.toggle()
            return
        if action in ('map','detail'):
            self.help_target = self.search = None
            mode = 'quest' if action=='detail' and r.book.tracked() else action
            if mode!='quest' and self.peek!=mode and not (r.fix and r.boxes):
                self.peek = None
                self.peek_total = 0.
                self.notify('等待定位后再展开')
                r.update_guide()
                return
            self.peek = None if self.peek==mode else mode
            dur = 7 if action=='map' else 15
            self.until = now+dur if self.peek else 0.
            self.peek_total = float(dur) if self.peek else 0.
            if mode=='quest':
                self.quest_shown = (r.tracker.current,r.tracker.step)
        elif action=='view':
            self.peek = None
            self.mode = {'精简':'仅箭头','仅箭头':'隐藏','隐藏':'精简'}.get(self.mode,'精简')
            self.notify('提示已隐藏' if self.mode=='隐藏' else '灵动岛' if self.mode=='精简' else self.mode)
        elif action=='undo':
            if last in r.plan.spots:
                r.ui.undo()
                self.notify('已撤销 · '+r.plan.spots[last].name[:8])
            else:
                self.notify('没有可撤销的记录')
        elif action=='recover':
            n = self.recover_target(now)
            if n is None:
                self.notify(self.recover_hint(None))
            else:
                r.confirm(n,'快捷补记')
                self.notify('已补记 · '+INFO[n]['id'])
        elif first is None:
            self.notify('请等待定位和目标')
        elif action=='skip':
            r.ui.skip()
            r.plan.route.clear()
            self.notify('已切换目标')
        elif action=='mark':
            self.peek = None
            r.confirm(first)
            self.notify('已记录 · '+r.plan.spots[first].name[:8])
        if action in ('map','detail','view') and self.mode!='完整面板' and self.frame!='完整面板':
            self.window(self.mode)
            r.update_guide()
            return
        r.last_drawn = None
        if action in ('skip','mark','undo'):
            r.update_guide()
        r.render()

    def notify(self,text):
        if self.peek=='area':
            self.collapse()
        self.r.notice = text
        self.r.reward_until = time.monotonic()+1.6

    def scene_distance(self,n: int) -> float:
        r = self.r
        entry = ENTRIES.get(r.atlas.entry) if n==r.atlas.target else None
        spot = r.plan.spots[n]
        x,y = (entry['x'],entry['y']) if entry else (spot.x,spot.y)
        return math.hypot(x-r.fix.x,y-r.fix.y)

    def nearby_scene(self) -> int | None:
        r = self.r
        if (not self.hwnd or not r.live or not r.hud or self.mode!='精简' or self.pending_game
                or r.status!='已定位' or not r.fix or r.fix.score<.55 or (r.under and not r.atlas.entry)):
            return None
        if r.atlas.entry!=self.scene_entry:
            self.scene_entry = r.atlas.entry
            self.previewed.discard(r.atlas.target)
            self.helped.discard(r.atlas.target)
            self.approach = self.search = None
        for i in tuple(self.previewed):
            if self.scene_distance(i)*METRES>24:
                self.previewed.remove(i)
                self.helped.discard(i)
        if not r.boxes or self.hint or r.reward_active() or (r.password and not r.under):
            return None
        n = r.boxes[0][1]
        d = self.scene_distance(n)
        if n<=0 and n not in r.plan.rewards and not r.atlas.entry:
            return None
        limit = 18 if self.peek=='scene' and self.scene_id==n else 12
        return n if d*METRES<=limit else None

    def preview_quest(self) -> bool:
        r = self.r
        n = r.book.tracked()
        if not n:
            if self.peek=='quest':
                self.peek = None
            if self.hwnd:
                self.quest_shown = None
            return False
        key = (n,r.tracker.step)
        if (self.hwnd and r.hud and self.mode=='精简' and not self.pending_game
                and self.peek in (None,'quest','scene','area') and not self.hint and not r.reward_active()
                and key!=self.quest_shown):
            # 任务名仍在但步骤文字暂时消失时，不重复弹出同一份攻略。
            if not self.quest_shown or self.quest_shown[0]!=n or key[1] is not None:
                self.quest_shown = key
                self.peek,self.until,self.peek_total = 'quest',time.monotonic()+8,8.
                self.approach = None
        return self.peek=='quest'

    @property
    def area_note(self) -> str:
        return f'您已进入 {self.zone}' if self.peek=='area' else ''

    def area_counts(self, index: int) -> tuple[tuple[int,int],tuple[int,int]]:
        # 只在跨区时统计一次。与探查开关共用宝箱集合，推测和延后均不计入完成。
        plan,done = self.r.plan,set(self.r.done)
        boxes = collected = tasks = completed = 0
        for n,spot in plan.spots.items():
            if spot.area!=index or spot.underground:
                continue
            if n in plan.chests:
                boxes += 1
                collected += n in done
            else:
                tasks += 1
                completed += n in done
        return (collected,boxes),(completed,tasks)

    def area_blocked(self) -> bool:
        r,t = self.r,self.r.tracker
        obs = vars(r).get('observer')
        return bool(not r.live or not r.hud or r.minimized or self.pending_game or self.hint
                    or r.reward_active() or r.password or r.atlas.entry or (r.boxes and r.boxes[0][0]<=16)
                    or r.fast_target is not None or t.chest or t.lock or t.last_event or t.wall or t.scene
                    or t.code_exit or t.safe_exit or t.street_watch or t.package_entry or t.festival_watch
                    or time.monotonic()-t.last_loot<1.2
                    or (t.watch and t.watch.started is not None) or (obs and obs.awaiting_reward()))

    def update_area(self, now: float) -> None:
        r = self.r
        area = r.current_area() if self.hwnd and self.mode=='精简' and r.fix and r.fix.score>=.6 else ''
        if self.peek=='area' and (now>=self.until or area!=self.zone or self.area_blocked()):
            self.collapse()
        if area!=self.arriving:
            self.arriving,self.arrived_at = area,now
        if not area or area==self.zone or now-self.arrived_at<1.5 or area not in r.areas:
            return
        previous,self.zone = self.zone,area
        if not previous or self.peek or self.area_blocked():
            return
        self.area_progress = self.area_counts(r.areas.index(area))
        self.peek,self.until,self.peek_total = 'area',now+AREA_SECONDS,AREA_SECONDS
        r.last_drawn = None

    def search_help(self, n: int, now: float):
        r = self.r
        if n in self.helped or self.peek or n not in self.previewed or r.fix.score<.6:
            self.search = None
            return
        d = self.scene_distance(n)
        if (not self.search or self.search[0]!=n or d<self.search[2]-4
                or now-self.search[1]>45):
            self.search = n,now,d,r.fix
            return
        _,start,_,origin = self.search
        if now-start<12 or math.hypot(r.fix.x-origin.x,r.fix.y-origin.y)<6:
            return
        if r.tracker.chest or r.tracker.lock or r.observer.awaiting_reward():
            return
        self.helped.add(n)
        self.search = None
        self.help_target = n
        self.peek,self.until,self.peek_total = 'detail',now+7,7.

    def preview_scene(self):
        n = self.nearby_scene()
        if self.peek=='area' and n is not None:
            self.collapse()
        if self.help_target and (n!=self.help_target or self.peek!='detail'):
            if self.peek=='detail':
                self.peek = None
            self.help_target = None
        if self.peek=='scene' and self.scene_id!=n:
            self.peek = None
        if self.peek in ('map','detail') and n is not None:
            self.previewed.add(n)
            self.helped.add(n)
        if n is None:
            self.search = None
        elif n in self.previewed:
            self.search_help(n,time.monotonic())
        if n is None or n in self.previewed:
            self.approach = None
            return
        now = time.monotonic()
        if not self.approach or self.approach[0]!=n:
            self.approach = (n,now)
        elif now-self.approach[1]>=.45:
            self.previewed.add(n)
            self.approach = None
            self.peek,self.scene_id,self.until,self.peek_total = 'scene',n,now+6,6.

    def expire(self):
        tracker = self.r.tracker
        if tracker.current and time.monotonic()-tracker.seen>5:
            tracker.current = tracker.step = tracker.last_goal = None
            self.r.last_drawn = None
        if self.peek and time.monotonic()>=self.until:
            self.collapse()

    def window(self,kind):
        if kind==self.frame:
            return
        self.frame = kind
        root = self.r.root
        panel = kind in (None,'完整面板')
        root.attributes('-alpha',1. if panel else 0.)
        hwnd = gui.GetParent(root.winfo_id())
        style = gui.GetWindowLong(hwnd,wc.GWL_EXSTYLE)
        if panel:
            gui.SetWindowLong(hwnd,wc.GWL_EXSTYLE,style & ~PASS_THROUGH)
        else:
            gui.SetWindowLong(hwnd,wc.GWL_EXSTYLE,style | wc.WS_EX_LAYERED | PASS_THROUGH)

    def draw(self) -> bool:
        if self.pending_game:
            self.request_bar()
            return True
        kind = self.mode if self.hwnd else None
        if self.peek and kind=='完整面板':
            kind = '精简'
        self.window(kind)
        return kind not in (None,'完整面板')
