"""只响应当前游戏或助手的快捷操作。只在用户改键时接收新的键位。"""
import time
import win32api
import win32gui as gui
from gamepad import KEYS, MOUSE, MODS, HOLD


def down(vk:int) -> bool:
    return win32api.GetAsyncKeyState(vk)<0


def modifiers() -> int:
    return sum(bit for bit,(vk,_) in MODS.items() if down(vk))<<8


class Hotkeys:
    def __init__(self,r):
        self.r = r
        self.window = self.registered = self.requested = 0
        self.reset()
        self.held = set()
        r.root.bind('<KeyPress>',self.press)
        r.root.bind('<KeyRelease>',lambda e:self.held.discard(e.keycode))
        r.root.bind('<FocusOut>',lambda _:self.held.clear())

    def reset(self):
        self.triggered = False
        self.pending = None
        self.ready = False

    def register(self,code:int):
        if self.requested==code:
            return
        if self.registered:
            gui.UnregisterHotKey(self.window,1)
        self.registered = 0
        self.requested = code
        if not code:
            return
        if not self.window:
            cls = gui.WNDCLASS()
            cls.lpszClassName = 'RadarMenu'+str(id(self))
            cls.lpfnWndProc = {0x0312:self.hotkey}  # WM_HOTKEY
            cls.hInstance = win32api.GetModuleHandle(None)
            self.atom = gui.RegisterClass(cls)
            self.window = gui.CreateWindow(self.atom,'',0,0,0,0,0,-3,0,cls.hInstance,None)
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
        self.register(0)
        if self.window:
            gui.DestroyWindow(self.window)
            gui.UnregisterClass(self.atom,win32api.GetModuleHandle(None))
            self.window = 0

    def record(self,kind:str,action:str):
        pad = self.r.pad
        cancel = pad.listening==(kind,action)
        pad.record(None)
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
        if active and self.triggered:
            self.triggered = False
            r.play.toggle()
            return
        if not active:
            self.reset()
            return
        candidates = [(code,a) for table in pad.bindings.values() for a,code in table.items()
                      if code and (in_game or a=='menu') and code!=self.registered]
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
        if action in ('mark','undo'):
            value = first if action=='mark' else last
            if not self.pending:
                self.pending = (action,value,now)
            if (action,value)!=self.pending[:2] or value is None:
                self.ready = False
                return
            if now-self.pending[2]<HOLD:
                return
        self.ready = False
        if r.play.hwnd and gui.GetForegroundWindow()==r.play.hwnd:
            r.play.execute(action,first,last,now,'键鼠')
