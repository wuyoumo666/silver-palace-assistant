"""游戏内可点击和拖动的透明窗口，拖动时不激活。"""
import ctypes as ct
import math
import struct
import time
import win32con as wc
import win32gui as gui
from PIL import Image, ImageDraw
from island import Island
from docking import place, snap
from capture import map_box
from theme import make_surface

NO_ACTIVATE = 0x08000000
PASS_THROUGH = wc.WS_EX_TRANSPARENT | NO_ACTIVATE
CREATE_BITMAP = ct.windll.gdi32.CreateDIBSection
CREATE_BITMAP.restype = ct.c_void_p
CREATE_BITMAP.argtypes = (ct.c_void_p, ct.c_void_p, ct.c_uint, ct.POINTER(ct.c_void_p),
                           ct.c_void_p, ct.c_uint32)


class Surface:
    def __init__(self):
        flags = NO_ACTIVATE | wc.WS_EX_TOOLWINDOW | wc.WS_EX_LAYERED
        self.anchor = self.drag = self.pending = self.minus = None
        cls = gui.WNDCLASS()
        self.name = cls.lpszClassName = 'RadarGuide'+str(id(self))
        cls.hInstance = gui.GetModuleHandle(None)
        cls.hCursor = gui.LoadCursor(0,wc.IDC_HAND)
        cls.lpfnWndProc = self.mouse
        self.atom = gui.RegisterClass(cls)
        self.hwnd = gui.CreateWindowEx(flags, self.atom, '', wc.WS_POPUP, 0, 0, 1, 1, 0, 0, cls.hInstance, None)
        self.dc = gui.CreateCompatibleDC(0)
        self.bits = ct.c_void_p()
        self.bitmap = 0
        self.capacity = (0, 0)

    def mouse(self, hwnd, msg, wp, lp):
        # 窗口回调只处理鼠标和位移，菜单与 Tk 操作由主循环接手。
        if msg==wc.WM_MOUSEACTIVATE:
            return 3  # MA_NOACTIVATE
        if msg==wc.WM_CAPTURECHANGED:
            self.anchor = self.drag = None
            return 0
        if msg not in (wc.WM_LBUTTONDOWN,wc.WM_MOUSEMOVE,wc.WM_LBUTTONUP):
            return gui.DefWindowProc(hwnd,msg,wp,lp)
        pos = ct.c_short(lp).value,ct.c_short(lp>>16).value
        if msg==wc.WM_LBUTTONDOWN:
            self.anchor = pos
            self.drag = None
            gui.SetCapture(hwnd)
        elif self.anchor:
            x,y = (a-b for a,b in zip(pos,self.anchor))
            if self.drag or max(abs(x),abs(y))>=4:
                a,b,_,_ = gui.GetWindowRect(hwnd)
                self.drag = a+x,b+y
                gui.SetWindowPos(hwnd,0,*self.drag,0,0,wc.SWP_NOACTIVATE|wc.SWP_NOSIZE|wc.SWP_NOZORDER)
            if msg==wc.WM_LBUTTONUP:
                if self.drag:
                    self.pending = self.drag
                elif self.minus and gui.PtInRect(self.minus,pos):
                    self.pending = 'minimize'
                else:
                    self.pending = 'menu'
                self.anchor = self.drag = None
                gui.ReleaseCapture()
        return 0

    def allocate(self, width: int, height: int):
        # 固定步长，开合过程只改变展示范围，避免每帧创建 Windows 位图。
        data = struct.pack('<IiiHHIIiiII', 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        bitmap = CREATE_BITMAP(self.dc, data, 0, ct.byref(self.bits), None, 0)
        if not bitmap:
            raise ct.WinError()
        old = gui.SelectObject(self.dc, bitmap)
        if self.bitmap:
            gui.DeleteObject(old)
        else:
            self.original = old
        self.bitmap, self.capacity = bitmap, (width, height)

    def present(self, im: Image.Image, origin: tuple[int, int]):
        w, h = im.size
        if not self.bitmap or self.capacity[0] < w or self.capacity[1] < h:
            self.allocate(max(688, w), max(880, h))
        raw = im.convert('RGBa').tobytes('raw', 'BGRa', self.capacity[0] * 4)
        ct.memmove(self.bits, raw, len(raw))
        gui.UpdateLayeredWindow(self.hwnd, 0, origin, (w, h), self.dc, (0, 0), 0, (0, 0, 255, 1), 2)
        if not gui.IsWindowVisible(self.hwnd):
            gui.SetWindowPos(self.hwnd, wc.HWND_TOPMOST, 0, 0, 0, 0, wc.SWP_NOACTIVATE |
                             wc.SWP_SHOWWINDOW | wc.SWP_NOMOVE | wc.SWP_NOSIZE)

    def close(self):
        if self.bitmap:
            gui.SelectObject(self.dc, self.original)
            gui.DeleteObject(self.bitmap)
        gui.DeleteDC(self.dc)
        gui.DestroyWindow(self.hwnd)
        gui.UnregisterClass(self.atom,gui.GetModuleHandle(None))


def ease(t: float) -> float:
    """苹果灵动岛风格阻尼缓动：起步轻快、末段极柔和落位。"""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    return 1.0 - (1.0 - t) ** 4.2


def ease_spring(t: float) -> float:
    """展开用克制物理弹簧曲线：极轻微 1.5% 阻尼微弹后丝滑归位。"""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    return 1.0 - math.exp(-7.2 * t) * math.cos(3.4 * t)


def ease_close(t: float) -> float:
    """收起曲线：利落干脆的减速收口。"""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    return t * t * (3.0 - 2.0 * t)


def compose(head: Image.Image, body: Image.Image | None, progress: float, plain: bool) -> Image.Image:
    if plain and progress == 0:
        return head
    width, h = head.size
    height = h
    p_raw = max(0.0, progress)
    p = min(1.0, p_raw)
    if body and p_raw > 0:
        # Apple 灵动岛式宽高解耦，允许极轻微弹簧呼吸感
        w_t = 1.0 - (1.0 - p) ** 3.2
        h_t = (p * p * (3.0 - 2.0 * p) if p < 0.35 else p) + max(0.0, p_raw - 1.0) * 0.5
        width += round((body.width - width) * w_t)
        height += round((body.height + h * 0.14) * h_t)

    radius = round(h * (0.5 - 0.12 * p))
    alpha_top = round(228 + 15 * p)
    alpha_bot = round(238 + 10 * p)
    stroke = max(1, round(h / 40))
    still = p_raw in (0.0, 1.0)

    # Cult UI 灵动岛造型 + 柔雾深灰香槟金配色
    im = make_surface(
        width,
        height,
        radius,
        fill=(24, 25, 31, alpha_top),
        fill_bottom=(17, 18, 23, alpha_bot),
        outline=(217, 194, 152, round(54 + 18 * p)),
        outline_bottom=(229, 227, 222, round(24 + 10 * p)) if still else None,
        glint=(239, 227, 204, round(34 + 12 * p)),
        stroke=stroke,
        oversample=2 if still else 1,
    )

    if body and p > 0:
        fade = max(0.0, min(1.0, (p - 0.12) / 0.55))
        if fade > 0:
            margin = round(h * 0.22)
            # 内容轻柔向上浮入
            lift = round((1.0 - fade) * h * 0.22)
            top = round(h * (1.0 + 0.12 * p)) + lift
            bottom = min(body.height, height - top - round(margin * (1.0 - p)))
            if bottom > 0:
                clip = min(body.width, width)
                left = (body.width - clip) // 2
                part = body.crop((left, 0, left + clip, bottom)) if (p < 1 or bottom < body.height or clip < body.width) else body.copy()
                if fade < 1:
                    part.putalpha(part.getchannel('A').point(lambda a: round(a * fade)))
                im.alpha_composite(part, ((width - clip) // 2, top))
    im.alpha_composite(head, ((width - head.width) // 2, 0))
    return im


def _shortest_angle(a: float, b: float) -> float:
    return ((b - a + 180.0) % 360.0) - 180.0


class Guide:
    def __init__(self, radar):
        self.r = radar
        self.surface = self.job = self.bounds = None
        self.head = self.body = self.key = self.content = None
        self.level = self.goal = 0.0
        self.start = 0.0
        self.duration = 0.22
        self.since = 0.0
        # 方向箭头平滑旋转状态
        self.shown_angle: float | None = None
        self.angle_from: float | None = None
        self.angle_to: float | None = None
        self.angle_since = 0.0
        self.angle_dur = 0.14
        self._head_args: tuple | None = None

    def hide(self):
        if self.job is not None:
            self.r.root.after_cancel(self.job)
            self.job = None
        if self.surface and self.bounds:
            self.surface.pending = None
            if self.surface.anchor:
                gui.ReleaseCapture()
            gui.ShowWindow(self.surface.hwnd, wc.SW_HIDE)
        self.bounds = self.key = self.body = self.content = self.head = None
        self.level = self.goal = 0.0
        self.shown_angle = self.angle_from = self.angle_to = None
        self._head_args = None

    def close(self):
        self.hide()
        if self.surface:
            self.surface.close()
            self.surface = None

    def pointer(self):
        surface = self.surface
        if not surface or surface.pending is None:
            return
        action,surface.pending = surface.pending,None
        r = self.r
        if not r.play.hwnd or not r.frame_rect or gui.GetForegroundWindow()!=r.play.hwnd:
            return
        if action=='menu':
            r.play.toggle()
        elif action=='minimize':
            r.minimize()
        else:
            r.pad.position = snap(r.frame_rect,*action)
            r.pad.save()
            self.present()

    def _angle_animating(self) -> bool:
        return self.angle_to is not None and self.shown_angle is not None and abs(_shortest_angle(self.shown_angle, self.angle_to)) > 0.8

    def show(self, text: str, dx: float, dy: float):
        r = self.r
        if not r.frame_rect or not r.play.hwnd or gui.GetForegroundWindow() != r.play.hwnd:
            self.hide()
            return
        x, y, w, h = r.frame_rect
        scale = min(2.0, max(0.9, min(w / 1760, h / 990)))
        ui = Island(scale)
        mode = r.play.peek if r.play.peek == 'quest' or (r.fix and r.boxes) else None
        area = r.current_area() if text and r.play.mode!='仅箭头' and mode!='quest' else ''
        key = (text, dx, dy, r.frame_rect, area)
        changed = key != self.key
        now = time.perf_counter()

        if changed:
            target_ang = math.degrees(math.atan2(dx, -dy)) % 360.0
            has_arrow = math.hypot(dx, dy) >= 2 and not text.startswith(('暂无目标', '定位中', '已记录', '已撤销')) and not text.endswith(('已记', '已收'))
            if area and area!=text and not r.play.hint and not r.reward_active():
                text = area+' · '+text
            self._head_args = (scale, text, dx, dy)
            if has_arrow and self.shown_angle is not None and abs(_shortest_angle(self.shown_angle, target_ang)) >= 5.0:
                self.angle_from = self.shown_angle
                self.angle_to = target_ang
                self.angle_since = now
            else:
                self.shown_angle = target_ang if has_arrow else None
                self.angle_from = self.angle_to = None
            self.head = ui.header(text, dx, dy, self.shown_angle if has_arrow else None)
            self.plain = not text
            self.key = key

        if mode:
            ids = () if mode == 'quest' else tuple(row[1] for row in r.boxes[:1 if mode == 'scene' else 3])
            content = (mode, scale, ids, r.atlas.entry, r.tracker.current, r.tracker.step,
                       r.fix if mode == 'map' else None, r.play.device)
            if self.content != content:
                self.body = ui.body(r, mode)
                self.content = content
                changed = True

        goal = float(bool(mode and self.body))
        if goal != self.goal:
            self.start, self.goal = self.level, goal
            self.duration = max(0.08, abs(goal - self.start) ** 0.5 * (0.24 if goal else 0.185))
            self.since = time.perf_counter()
            if self.job is None:
                self.animate()
        elif self._angle_animating():
            if self.job is None:
                self.animate()
        elif changed and self.job is None:
            self.present()

    def animate(self):
        self.job = None
        now = time.perf_counter()
        if self.level != self.goal:
            t = min(1.0, (now - self.since) / self.duration)
            k = ease_spring(t) if self.goal > self.start else ease_close(t)
            self.level = self.start + (self.goal - self.start) * k
            if t >= 1.0:
                self.level = self.goal
                if not self.goal:
                    self.body = self.content = None

        if self._angle_animating() and self._head_args:
            at = min(1.0, (now - self.angle_since) / self.angle_dur)
            delta = _shortest_angle(self.angle_from, self.angle_to)
            self.shown_angle = (self.angle_from + delta * ease(at)) % 360.0
            if at >= 1.0:
                self.shown_angle = self.angle_to
                self.angle_from = self.angle_to = None
            scale, text, dx, dy = self._head_args
            self.head = Island(scale).header(text, dx, dy, self.shown_angle)

        before = time.perf_counter()
        self.present()
        if self.level != self.goal or self._angle_animating():
            elapsed = (time.perf_counter() - before) * 1000
            self.job = self.r.root.after(max(1, round(8 - elapsed)), self.animate)

    def layout(self):
        r = self.r
        scale,text,_,_ = self._head_args
        ui = Island(scale)
        p = ui.p
        if self.plain and not self.level:
            return self.head,None
        if r.pad.position=='left' and not self.level:
            mx,my,mw,mh = map_box(r.frame_rect)
            w = mx-r.frame_rect[0]-2*max(4,round(mw*.065))
            frame = ui.rail(self.head,text,w,mh)
            return frame,(0,mh-p(25),w,mh)
        head = self.head
        extra = min(p(31),p(344)-head.width)
        if extra>=p(21):
            head = Image.new('RGBA',(head.width+extra,head.height))
            head.alpha_composite(self.head)
            ui.label(ImageDraw.Draw(head),(head.width-extra*.6)/scale,19,'−',17,anchor='mm')
        frame = compose(head,self.body,self.level,self.plain)
        right = (frame.width+head.width)//2
        minus = (right-extra,0,right,head.height) if extra>=p(21) else None
        return frame,minus

    def present(self):
        if not self.r.play.hwnd or gui.GetForegroundWindow() != self.r.play.hwnd:
            self.hide()
            return
        if not self.surface:
            self.surface = Surface()
        if self.surface.anchor:
            return
        frame, self.surface.minus = self.layout()
        left,y = place(self.r.frame_rect,frame.size,self.r.pad.position)
        self.surface.present(frame, (left, y))
        self.bounds = (left, y, left + frame.width, y + frame.height)
