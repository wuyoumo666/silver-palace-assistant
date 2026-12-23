"""只响应当前游戏或助手的快捷操作。只在用户改键时接收新的键位。"""
import ctypes as ct
import struct
import time
import win32api
import win32gui as gui
from gamepad import KEYS, MOUSE, MODS, HOLD


# RAWINPUTHEADER 后是 RAWMOUSE，按钮变化标志在对齐后的第二个 DWORD。
HEADER = struct.calcsize('@IIPP')
MOUSE_DOWN = {4:0x10, 5:0x40, 6:0x100}


def watch_buttons(hwnd:int) -> bool:
    # 仅接收鼠标消息副本，不拦截游戏输入。传入 0 时解除注册。
    device = struct.pack('@HHIP',1,2,0x100 if hwnd else 1,hwnd)
    return bool(ct.windll.user32.RegisterRawInputDevices(device,1,len(device)))


def button_flags(handle:int) -> int:
    data = ct.create_string_buffer(HEADER+24)
    size = ct.c_uint(len(data))
    count = ct.windll.user32.GetRawInputData(ct.c_void_p(handle),0x10000003,data,ct.byref(size),HEADER)
    if count!=len(data) or struct.unpack_from('I',data)[0]!=0:
        return 0
    return struct.unpack_from('H',data,HEADER+4)[0]


def down(vk:int) -> bool:
    return win32api.GetAsyncKeyState(vk)<0


def modifiers() -> int:
    return sum(bit for bit,(vk,_) in MODS.items() if down(vk))<<8


class Hotkeys:
    def __init__(self,r):
        self.r = r
        self.window = self.registered = self.requested = 0
        self.mouse_code = self.mouse_owner = 0
        self.raw = False
        self.mouse_held = True
        self.pulse = None
        self.last_mouse = -1.
        self.reset()
        self.held = set()
        r.root.bind('<KeyPress>',self.press)
        r.root.bind('<KeyRelease>',lambda e:self.held.discard(e.keycode))
        r.root.bind('<FocusOut>',lambda _:self.held.clear())

    def reset(self):
        self.pulse = None
        self.triggered = False
        self.pending = None
        self.ready = False

    def ensure_window(self):
        if self.window:
            return
        cls = gui.WNDCLASS()
        cls.lpszClassName = 'RadarMenu'+str(id(self))
        cls.lpfnWndProc = {0x0312:self.hotkey,0x00ff:self.mouse_input}
        cls.hInstance = win32api.GetModuleHandle(None)
        self.atom = gui.RegisterClass(cls)
        self.window = gui.CreateWindow(self.atom,'',0,0,0,0,0,-3,0,cls.hInstance,None)

    def watch_menu(self,code:int=0,owner:int=0):
        if (code,owner)==(self.mouse_code,self.mouse_owner):
            return
        self.mouse_code,self.mouse_owner = code,owner
        self.pulse = None
        self.mouse_held = True
        if code and not self.raw:
            self.ensure_window()
            self.raw = watch_buttons(self.window)
            if not self.raw:
                self.r.report('鼠标菜单：使用按住检测')
        elif not code and self.raw:
            watch_buttons(0)
            self.raw = False

    def mouse_input(self,hwnd,msg,wp,lp):
        # 界面忙于定位时短按可能已松开。只暂存菜单按钮，不在窗口回调中切换焦点。
        mask = MOUSE_DOWN.get(self.mouse_code&255,0)
        if mask and button_flags(lp)&mask and gui.GetForegroundWindow()==self.mouse_owner:
            age = (win32api.GetTickCount()-ct.windll.user32.GetMessageTime()) & 0xffffffff
            if age<=500:
                self.pulse = time.monotonic()-age/1000,modifiers()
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
        if pulse and (now-at>.5 or at-self.last_mouse<.025):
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
        self.register(kb['menu'] if active else 0)
        mouse = pad.bindings['鼠标']['menu'] if active else 0
        owner = (r.play.hwnd if in_game else r.play.panel()) if mouse else 0
        self.watch_menu(mouse,owner)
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
        candidates = [(code,a) for table in pad.bindings.values() for a,code in table.items()
                      if code and (in_game or a=='menu') and code not in (self.registered,mouse)]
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
        if len(matches)!=1:
            self.ready = False
            return
        action = matches[0]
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
                    r.play.notify(r.play.recover_hint(value))
                    r.update_guide()
            if (action,value)!=self.pending[:2] or value is None:
                self.ready = False
                return
            if now-self.pending[2]<HOLD:
                return
        self.ready = False
        if r.play.hwnd and gui.GetForegroundWindow()==r.play.hwnd:
            r.play.execute(action,first,last,now,'键鼠')
