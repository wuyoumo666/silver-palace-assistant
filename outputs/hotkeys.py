"""只响应当前游戏或助手的快捷操作。只在用户改键时接收新的键位。"""
import ctypes as ct
from ctypes import wintypes as wt
from collections import deque
import struct
import time
import win32api
import win32gui as gui
from gamepad import KEYS, MOUSE, MODS, HOLD


# RAWINPUTHEADER 后是 RAWMOUSE，按钮变化标志在对齐后的第二个 DWORD。
HEADER = struct.calcsize('@IIPP')
MOUSE_DOWN = {4:0x10, 5:0x40, 6:0x100}
INSTANT = ('map','detail','skip','view')
F6 = 0x75


def debug_key_available(pad) -> bool:
    return pad.desktop and all(code&255 != F6 for code in pad.bindings['键盘'].values())

class RawDevice(ct.Structure):
    _fields_ = [('page',wt.USHORT),('usage',wt.USHORT),('flags',wt.DWORD),('target',wt.HWND)]


user32 = ct.windll.user32
user32.RegisterRawInputDevices.argtypes = (ct.POINTER(RawDevice),wt.UINT,wt.UINT)
user32.RegisterRawInputDevices.restype = wt.BOOL
user32.GetRawInputData.argtypes = (wt.HANDLE,wt.UINT,wt.LPVOID,ct.POINTER(wt.UINT),wt.UINT)
user32.GetRawInputData.restype = wt.UINT


def watch_buttons(hwnd:int, usages:tuple[int,...]=(2,)) -> bool:
    # 鼠标 2、键盘 6 只接收副本。RIDEV_INPUTSINK 不拦截游戏输入。
    devices = (RawDevice*len(usages))(*(RawDevice(1,u,0x100 if hwnd else 1,hwnd) for u in usages))
    return bool(user32.RegisterRawInputDevices(devices,len(usages),ct.sizeof(RawDevice)))


def raw_event(handle:int) -> tuple[int,int]:
    data = ct.create_string_buffer(HEADER+24)
    size = ct.c_uint(len(data))
    count = user32.GetRawInputData(handle,0x10000003,data,ct.byref(size),HEADER)
    kind = struct.unpack_from('I',data)[0]
    if kind==0 and count==HEADER+24:
        return 0,struct.unpack_from('H',data,HEADER+4)[0]
    if kind==1 and HEADER+16<=count<=len(data):
        flags,vk = struct.unpack_from('H2xH',data,HEADER+2)
        return vk,flags
    return 0,0


def down(vk:int) -> bool:
    return win32api.GetAsyncKeyState(vk)<0


def modifiers() -> int:
    return sum(bit for bit,(vk,_) in MODS.items() if down(vk))<<8


class Hotkeys:
    def __init__(self,r):
        self.r = r
        self.window = self.registered = self.requested = 0
        self.mouse_code = self.mouse_owner = 0
        self.mouse_extra: tuple[int, ...] = ()
        self.keyboard_extra: tuple[int, ...] = ()
        self.raw_held: set[int] = set()
        self.raw = False
        self.mouse_held = True
        self.pulse = None
        self.action_pulses: deque[tuple[int,float,int]] = deque()
        self.last_mouse = -1.
        self.last_action_by_vk: dict[int, float] = {}
        self.reset()
        self.held = set()
        r.root.bind('<KeyPress>',self.press)
        r.root.bind('<KeyRelease>',lambda e:self.held.discard(e.keycode))
        r.root.bind('<FocusOut>',lambda _:self.held.clear())

    def reset(self):
        self.pulse = None
        self.action_pulses.clear()
        self.triggered = False
        self.pending = None
        self.ready = False
        play = getattr(self.r, 'play', None)
        if play is not None and isinstance(getattr(play, 'key_hint', None), str) and play.key_hint:
            play.key_hint = ''
            if isinstance(getattr(play, 'hint', None), str) and play.hint:
                play.hint = ''
                self.r.update_guide()

    def ensure_window(self):
        if self.window:
            return
        cls = gui.WNDCLASS()
        cls.lpszClassName = 'RadarMenu'+str(id(self))
        cls.lpfnWndProc = {0x0312:self.hotkey,0x00ff:self.mouse_input}
        cls.hInstance = win32api.GetModuleHandle(None)
        self.atom = gui.RegisterClass(cls)
        self.window = gui.CreateWindow(self.atom,'',0,0,0,0,0,-3,0,cls.hInstance,None)

    def watch_menu(self,code:int=0,owner:int=0,extra:tuple[int,...]=(),keyboard:tuple[int,...]=()):
        if (code,owner,extra,keyboard)==(self.mouse_code,self.mouse_owner,self.mouse_extra,self.keyboard_extra):
            return
        old = self.usages()
        self.mouse_code,self.mouse_owner,self.mouse_extra = code,owner,extra
        self.keyboard_extra = keyboard
        self.pulse = None
        self.action_pulses.clear()
        self.raw_held = {vk for vk in keyboard if down(vk)}
        self.mouse_held = True
        usages = self.usages()
        if self.raw and old!=usages:
            watch_buttons(0,old)
            self.raw = False
        if usages and not self.raw:
            self.ensure_window()
            self.raw = watch_buttons(self.window,usages)
            if not self.raw:
                self.r.report('键鼠：使用按住检测')

    def usages(self) -> tuple[int,...]:
        return ((2,) if self.mouse_code or self.mouse_extra else ()) + ((6,) if self.keyboard_extra else ())

    def mouse_input(self,hwnd,msg,wp,lp):
        # 只保存当前游戏已绑定的瞬时键，不在窗口回调中执行动作。
        if not self.mouse_owner or gui.GetForegroundWindow()!=self.mouse_owner:
            return gui.DefWindowProc(hwnd,msg,wp,lp)
        vk,flags = raw_event(lp)
        if vk:
            if flags&1:
                self.raw_held.discard(vk)
                return gui.DefWindowProc(hwnd,msg,wp,lp)
            if vk not in self.keyboard_extra or vk in self.raw_held:
                return gui.DefWindowProc(hwnd,msg,wp,lp)
            self.raw_held.add(vk)
        elif not flags:
            return gui.DefWindowProc(hwnd,msg,wp,lp)
        age = (win32api.GetTickCount()-user32.GetMessageTime()) & 0xffffffff
        if age<=500:
            now = time.monotonic()
            at = now-age/1000
            mods = modifiers()
            while self.action_pulses and now-self.action_pulses[0][1]>.5:
                self.action_pulses.popleft()
            if vk:
                self.action_pulses.append((vk,at,mods))
            else:
                if flags & MOUSE_DOWN.get(self.mouse_code&255,0):
                    self.pulse = at,mods
                for key in self.mouse_extra:
                    if flags & MOUSE_DOWN.get(key,0):
                        self.action_pulses.append((key,at,mods))
        return gui.DefWindowProc(hwnd,msg,wp,lp)

    def mouse_menu(self,code:int) -> bool:
        if not code:
            return False
        key = code&255
        held = down(key)
        pressed = held and not self.mouse_held
        self.mouse_held = held
        pulse,self.pulse = self.pulse,None
        if not (pressed or pulse):
            return False
        now = time.monotonic()
        at,mods = pulse if pulse else (now,modifiers())
        # 只去重延迟送达的同一次鼠标消息。已松开再按下时，不能吞掉回游戏的操作。
        if pulse and (now - at > .5 or at - self.last_mouse < .025):
            return False
        # 冲刺时允许单独绑定的侧键，明确绑定了 Shift 组合的操作优先。
        if mods!=code&0xff00:
            if code!=key or mods!=0x400 or (mods|key) in self.r.pad.bindings['鼠标'].values():
                return False
        if gui.GetForegroundWindow()!=self.mouse_owner:
            return False
        self.last_mouse = now
        return True

    def register(self,code:int):
        if self.requested==code:
            return
        if self.registered:
            gui.UnregisterHotKey(self.window,1)
        self.registered = 0
        self.requested = code
        if not code:
            return
        self.ensure_window()
        try:
            gui.RegisterHotKey(self.window,1,(code>>8)|0x4000,code&255)  # MOD_NOREPEAT
            self.registered = code
        except gui.error:
            self.r.pad.message = '菜单键已被其他程序占用，请换键'

    def hotkey(self,hwnd,msg,wparam,lparam):
        if self.registered and self.registered&255==lparam>>16:
            # Windows 在 Tk 分发消息时调用这里，不能重入 Tk。
            self.triggered = True
        return 0

    def close(self):
        self.watch_menu()
        self.register(0)
        if self.window:
            gui.DestroyWindow(self.window)
            gui.UnregisterClass(self.atom,win32api.GetModuleHandle(None))
            self.window = 0

    def record(self,kind:str,action:str):
        pad = self.r.pad
        cancel = pad.listening==(kind,action)
        pad.record(None)
        self.watch_menu()
        self.register(0)
        self.reset()
        if not cancel:
            pad.listening = kind,action
            self.r.cv.focus_set()

    def press(self,event):
        r = self.r
        pad = r.pad
        vk = event.keycode
        if vk in self.held and vk not in (37,38,39,40):
            return 'break'
        self.held.add(vk)
        if pad.listening:
            if pad.listening[0]=='键盘' and vk in KEYS:
                pad.bind_key(*pad.listening,modifiers()|vk)
                r.render()
            return 'break'
        if pad.edit:
            return 'break'
        move = {37:'←',38:'↑',39:'→',40:'↓',9:'prev' if event.state&1 else 'next',
                13:'ok',32:'ok'}.get(vk)
        if move:
            r.ui.navigate(move)
            return 'break'

    def instant(self, debug_key: bool = False) -> bool:
        play = self.r.play
        now = time.monotonic()
        while self.action_pulses:
            vk,at,mods = self.action_pulses.popleft()
            if now-at>.5 or at-self.last_action_by_vk.get(vk,-1.)<.22:
                continue
            table = self.r.pad.bindings['鼠标' if vk in MOUSE else '键盘']
            code = vk|mods
            if mods==0x400 and code not in table.values():
                code = vk
            hits = [a for a in INSTANT if table[a]==code]
            if debug_key and vk==F6 and not mods and play.hwnd and gui.GetForegroundWindow()==play.hwnd:
                self.last_action_by_vk[vk] = at
                self.ready = False
                self.r.save_debug_capture('F6')
                return True
            if len(hits)==1 and play.hwnd and gui.GetForegroundWindow()==play.hwnd:
                self.last_action_by_vk[vk] = at
                self.ready = False
                self.pending = None
                play.execute(hits[0],*play.targets(),now,'键鼠')
                return True
        return False

    def poll(self,in_game:bool,in_menu:bool):
        r,pad = self.r,self.r.pad
        if pad.listening and pad.listening[0]=='鼠标' and in_menu:
            key = next((vk for vk in MOUSE if down(vk)),None)
            if not key:
                self.ready = True
            elif self.ready:
                self.ready = False
                pad.bind_key(*pad.listening,modifiers()|key)
                r.render()
            return
        active = pad.desktop and not (pad.listening or pad.edit) and (in_game or in_menu and r.play.target)
        kb = pad.bindings['键盘']
        ms = pad.bindings['鼠标']
        self.register(kb['menu'] if active else 0)
        mouse = ms['menu'] if active else 0
        def extra(table):
            return tuple(sorted({table[a]&255 for a in INSTANT if table[a]})) if active and in_game else ()
        buttons,keyboard = extra(ms),extra(kb)
        debug_key = active and in_game and getattr(r,'debug_capture',None) is not None and debug_key_available(pad)
        if debug_key:
            keyboard += (F6,)
        owner = (r.play.hwnd if in_game else r.play.panel()) if (mouse or buttons or keyboard) else 0
        self.watch_menu(mouse,owner,buttons,keyboard)
        if not active:
            self.reset()
            return
        via_mouse = self.mouse_menu(mouse)
        if via_mouse or self.triggered:
            self.reset()
            if via_mouse:
                r.report('鼠标菜单：请求展开' if in_game else '鼠标菜单：请求回游戏')
            r.play.toggle()
            return
        if in_game and self.action_pulses and self.instant(debug_key):
            return
        candidates = [(code,a) for table in pad.bindings.values() for a,code in table.items()
                      if code and (in_game or a=='menu') and code not in (self.registered,mouse)]
        if debug_key:
            candidates.append((F6,'debug'))
        if not candidates:
            return
        held = [pair for pair in candidates if down(pair[0]&255)]
        if not held:
            self.reset()
            self.ready = True
            return
        if not self.ready:
            return
        mods = modifiers()
        matches = [a for code,a in held if code&0xff00==mods]
        if not matches and mods==0x400:
            matches = [a for code,a in held if code<=255 and (a in INSTANT or code in MOUSE)
                       and (0x400|code) not in (ms if code in MOUSE else kb).values()]
        if len(matches)!=1:
            self.ready = False
            return
        action = matches[0]
        if action=='debug':
            self.ready = False
            now = time.monotonic()
            if now-self.last_action_by_vk.get(F6,-1.)>=.22 and gui.GetForegroundWindow()==r.play.hwnd:
                self.last_action_by_vk[F6] = now
                r.save_debug_capture('F6')
            return
        if action=='menu':
            self.ready = False
            r.play.toggle()
            return
        first,last = r.play.targets()
        now = time.monotonic()
        if action in ('mark','undo','recover'):
            value = r.play.recover_target(now) if action=='recover' else first if action=='mark' else last
            if not self.pending:
                self.pending = (action,value,now)
                if action=='recover':
                    hint_text = r.play.recover_hint(value)
                    r.play.key_hint = hint_text if value is not None else ''
                    r.play.notify(hint_text)
                    r.update_guide()
                elif isinstance(getattr(getattr(r, 'plan', None), 'spots', None), dict) and value in r.plan.spots:
                    verb = '标记' if action=='mark' else '撤销'
                    r.play.key_hint = f'继续按住{verb} · {r.plan.spots[value].name[:8]}'
                    r.play.hint = r.play.key_hint
                    r.update_guide()
            if (action,value)!=self.pending[:2] or value is None:
                self.ready = False
                if isinstance(getattr(r.play, 'key_hint', None), str) and r.play.key_hint:
                    r.play.key_hint = r.play.hint = ''
                    r.update_guide()
                return
            if now-self.pending[2]<HOLD:
                return
            if isinstance(getattr(r.play, 'key_hint', None), str):
                r.play.key_hint = r.play.hint = ''
        self.ready = False
        if action in INSTANT:
            for code,act in held:
                if act==action:
                    if now-self.last_action_by_vk.get(code&255,-1.)<.22:
                        return
                    self.last_action_by_vk[code&255] = now
        if r.play.hwnd and gui.GetForegroundWindow()==r.play.hwnd:
            r.play.execute(action,first,last,now,'键鼠')
