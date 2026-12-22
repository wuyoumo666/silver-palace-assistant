"""全屏游戏在前台时的快捷操作和临时卡片。"""
import ctypes
import os
import math
from navigation import METRES
from capture import game_window
import time
import win32con as wc
import win32gui as gui
from guide import PASS_THROUGH
from gamepad import BUTTONS
from hotkeys import Hotkeys


class Play:
    def __init__(self,r):
        self.r = r
        self.hwnd = self.job = self.peek = None
        self.mode = r.pad.mode
        self.until = 0.
        self.approach: tuple[int,float] | None = None
        self.previewed: set[int] = set()
        self.scene_id = None
        self.quest_shown = None
        self.frame = None
        self.hint = ''
        self.reconnect = 0.
        self.pending_game = None
        self.pending_until = 0.
        self.locate_until = 0.
        self.target = None
        self.switching = False
        self.device = '手柄'
        self.nav_mask = None
        self.keys = Hotkeys(r)

    def locating(self) -> bool:
        return self.r.live and not self.r.fix and time.monotonic()<self.locate_until

    def poll_start(self):
        if self.job is None:
            self.job = self.r.root.after(30,self.poll)

    def focus(self,hwnd):
        if hwnd==self.hwnd:
            return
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
        self.hint = ''
        self.peek = self.approach = self.scene_id = None
        self.r.pad.record(None)
        self.r.pad.reset()
        self.r.last_drawn = None

    def stop(self):
        if self.job is not None:
            self.r.root.after_cancel(self.job)
            self.job = None
        self.focus(None)
        self.previewed.clear()
        self.quest_shown = None
        self.target = self.pending_game = None
        self.switching = False
        self.keys.register(0)
        self.keys.reset()
        self.r.pad.reset()
        self.mode = self.r.pad.mode
        self.window(None)

    def panel(self) -> int:
        return gui.GetParent(self.r.root.winfo_id())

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
        self.switch_focus(current,self.panel())

    def open_menu(self,game:int):
        r = self.r
        if self.pending_game and r.notice.startswith('菜单未打开'):
            r.reward_until = 0.
        self.pending_game = None
        self.target = game
        self.focus(None)
        self.nav_mask = None
        r.status = '已暂停' if r.fix else '等待游戏'
        r.reset_scan()
        r.last_frame = None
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

    def allow_return(self):
        # 只在助手位于前台时申请本进程下次切换的权限，其他输入可能使它失效。
        if gui.GetForegroundWindow()==self.panel():
            ctypes.windll.user32.AllowSetForegroundWindow(os.getpid())

    @staticmethod
    def activate(hwnd:int):
        try:
            if gui.IsIconic(hwnd):
                gui.ShowWindow(hwnd,wc.SW_RESTORE)
            gui.SetForegroundWindow(hwnd)
        except gui.error:
            pass

    def resume(self):
        r = self.r
        hwnd = self.target
        if not hwnd or gui.GetForegroundWindow()!=self.panel():
            return
        if not (gui.IsWindow(hwnd) and game_window(hwnd)):
            self.target = None
            r.ui.return_bar()
            r.render()
            return
        self.allow_return()
        self.switch_focus(self.panel(),hwnd)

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
                if dest==self.panel():
                    self.open_menu(source)
                else:
                    self.focus(dest)
                    self.window('精简')
                    r.frame_rect = None
            elif foreground==source and source==self.hwnd:
                self.pending_game = source
                self.pending_until = time.monotonic()+6
                self.peek = None
                self.notify('菜单未打开 · 请按 Alt+Tab')
                r.render()
            elif foreground==source:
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
                    self.check(mask,time.monotonic())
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

    def check(self,mask:int|None,now:float):
        r = self.r
        first,last = self.targets()
        action = r.pad.feed(mask,now,first,last)
        hint = ''
        if r.pad.action in ('mark','undo'):
            n = r.pad.target
            verb = '标记' if r.pad.action=='mark' else '撤销'
            if n in r.plan.spots:
                hint = f'继续按住{verb} · {r.plan.spots[n].name[:8]}'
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
        if action=='menu':
            self.toggle()
            return
        if action in ('map','detail'):
            mode = 'quest' if action=='detail' and r.book.tracked() else action
            self.peek = None if self.peek==mode else mode
            self.until = now+(7 if action=='map' else 15)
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
        r.render()

    def notify(self,text):
        self.r.notice = text
        self.r.reward_until = time.monotonic()+1.6

    def nearby_scene(self) -> int | None:
        r = self.r
        if (not self.hwnd or not r.live or not r.hud or self.mode!='精简' or self.pending_game
                or r.status!='已定位' or not r.fix or r.fix.score<.55 or r.under):
            return None
        for i in tuple(self.previewed):
            spot = r.plan.spots[i]
            if math.hypot(spot.x-r.fix.x,spot.y-r.fix.y)*METRES>24:
                self.previewed.remove(i)
        if not r.boxes or r.atlas.entry or self.hint or r.reward_active() or r.password:
            return None
        d,n = r.boxes[0][:2]
        if n<=0 and n not in r.plan.rewards:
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
                and self.peek in (None,'quest','scene') and not self.hint and not r.reward_active()
                and key!=self.quest_shown):
            # 任务名仍在但步骤文字暂时消失时，不重复弹出同一份攻略。
            if not self.quest_shown or self.quest_shown[0]!=n or key[1] is not None:
                self.quest_shown = key
                self.peek,self.until = 'quest',time.monotonic()+8
                self.approach = None
        return self.peek=='quest'

    def preview_scene(self):
        n = self.nearby_scene()
        if self.peek=='scene' and self.scene_id!=n:
            self.peek = None
        if self.peek in ('map','detail') and n is not None:
            self.previewed.add(n)
        if n is None or n in self.previewed:
            self.approach = None
            return
        now = time.monotonic()
        if not self.approach or self.approach[0]!=n:
            self.approach = (n,now)
        elif now-self.approach[1]>=.45:
            self.previewed.add(n)
            self.approach = None
            self.peek,self.scene_id,self.until = 'scene',n,now+6

    def expire(self):
        tracker = self.r.tracker
        if tracker.current and time.monotonic()-tracker.seen>5:
            tracker.current = tracker.step = tracker.last_goal = None
            self.r.last_drawn = None
        if self.peek and time.monotonic()>=self.until:
            self.peek = None
            self.r.last_drawn = None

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
