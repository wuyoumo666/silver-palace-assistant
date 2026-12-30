"""游戏内可拖动、不激活的逐像素透明窗口。九宫格壳体和可打断的开合弹簧。"""
from functools import lru_cache
import ctypes as ct
import math
import struct
import threading
import time
import win32api
import win32con as wc
import win32gui as gui
from PIL import Image, ImageChops, ImageDraw
from island import Island, aura_glow, header_mood, hold_ring, icon, icon_kind, HEAD_H
from docking import Position, banner_top, place, snap
from capture import Rect, map_box

NO_ACTIVATE = 0x08000000
PASS_THROUGH = wc.WS_EX_TRANSPARENT | NO_ACTIVATE
CREATE_BITMAP = ct.windll.gdi32.CreateDIBSection
CREATE_BITMAP.restype = ct.c_void_p
CREATE_BITMAP.argtypes = (ct.c_void_p, ct.c_void_p, ct.c_uint, ct.POINTER(ct.c_void_p),
                           ct.c_void_p, ct.c_uint32)


class _HiResTimer:
    """按需开启 Windows 1ms 系统时钟：只在弹簧动画那 ~0.35s 激活，静止立即释放零耗电。"""

    def __init__(self):
        self._active = False
        try:
            self._winmm = ct.windll.winmm
        except OSError:
            self._winmm = None

    def acquire(self):
        if not self._active and self._winmm:
            self._winmm.timeBeginPeriod(1)
            self._active = True

    def release(self):
        if self._active and self._winmm:
            self._winmm.timeEndPeriod(1)
            self._active = False


def _target_frame_ms() -> float:
    """按显示器刷新率自动匹配目标帧率（60Hz 屏锁 60fps 不白画，高刷屏锁 120fps 丝滑省电）。"""
    try:
        hz = int(win32api.EnumDisplaySettings(None, -1).DisplayFrequency)
    except Exception:
        hz = 60
    fps = max(60, min(120, hz if hz >= 50 else 60))
    return 1000.0 / fps


def _island_scale(frame: Rect, position: Position, user_scale: float) -> float:
    _, _, w, h = frame
    scale = min(2.0, max(0.75, min(w / 1760, h / 990) * user_scale))
    if position is None:
        # 游戏 UI 可缩小到 80%，独立放大的胶囊仍要给横幅留出整个采集区。
        margin = max(1, round(2 * min(w / 1920, h / 1080)))
        scale = min(scale, max(1, banner_top(frame) - margin) / HEAD_H)
    return scale


class Surface:
    def __init__(self):
        flags = NO_ACTIVATE | wc.WS_EX_TOOLWINDOW | wc.WS_EX_LAYERED
        self.anchor = self.drag = self.pending = self.minus = None
        self.bounds: Rect | None = None
        cls = gui.WNDCLASS()
        self.name = cls.lpszClassName = 'RadarGuide' + str(id(self))
        cls.hInstance = gui.GetModuleHandle(None)
        cls.hCursor = gui.LoadCursor(0, wc.IDC_HAND)
        cls.lpfnWndProc = self.mouse
        self.atom = gui.RegisterClass(cls)
        self.hwnd = gui.CreateWindowEx(flags, self.atom, '', wc.WS_POPUP, 0, 0, 1, 1, 0, 0, cls.hInstance, None)
        self.dc = gui.CreateCompatibleDC(0)
        self.bits = ct.c_void_p()
        self.bitmap = 0
        self.capacity = (0, 0)
        self.alpha = 255
        self._passthrough = False

    def set_passthrough(self, enabled: bool):
        flag = bool(enabled)
        if flag == self._passthrough:
            return
        self._passthrough = flag
        style = gui.GetWindowLong(self.hwnd, wc.GWL_EXSTYLE)
        new_style = (style | wc.WS_EX_TRANSPARENT) if flag else (style & ~wc.WS_EX_TRANSPARENT)
        gui.SetWindowLong(self.hwnd, wc.GWL_EXSTYLE, new_style)

    def mouse(self, hwnd, msg, wp, lp):
        # 窗口回调只处理鼠标和位移，菜单与 Tk 操作由主循环接手。
        if msg == wc.WM_MOUSEACTIVATE:
            return 3  # MA_NOACTIVATE
        if msg == wc.WM_CAPTURECHANGED:
            self.anchor = self.drag = None
            return 0
        if msg == wc.WM_RBUTTONUP:
            self.pending = 'collapse'
            return 0
        if msg not in (wc.WM_LBUTTONDOWN, wc.WM_MOUSEMOVE, wc.WM_LBUTTONUP):
            return gui.DefWindowProc(hwnd, msg, wp, lp)
        pos = ct.c_short(lp).value, ct.c_short(lp >> 16).value
        if msg == wc.WM_LBUTTONDOWN:
            self.anchor = pos
            self.drag = None
            gui.SetCapture(hwnd)
        elif self.anchor:
            x, y = (a - b for a, b in zip(pos, self.anchor))
            if self.drag or max(abs(x), abs(y)) >= 4:
                a, b, right, bottom = gui.GetWindowRect(hwnd)
                self.drag = a + x, b + y
                gui.SetWindowPos(hwnd, 0, *self.drag, 0, 0, wc.SWP_NOACTIVATE | wc.SWP_NOSIZE | wc.SWP_NOZORDER)
                self.bounds = (a + x, b + y, right + x, bottom + y)
            if msg == wc.WM_LBUTTONUP:
                if self.drag:
                    self.pending = self.drag
                elif self.minus and gui.PtInRect(self.minus, pos):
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
            cap_w = max(self.capacity[0], ((w + 63) // 64) * 64)
            cap_h = max(self.capacity[1], ((h + 63) // 64) * 64)
            self.allocate(cap_w, cap_h)
        raw = im.convert('RGBa').tobytes('raw', 'BGRa', self.capacity[0] * 4)
        ct.memmove(self.bits, raw, len(raw))
        gui.UpdateLayeredWindow(self.hwnd, 0, origin, (w, h), self.dc, (0, 0), 0, (0, 0, 255, 1), 2)
        x, y = origin
        self.bounds = (x, y, x + w, y + h)
        if not gui.IsWindowVisible(self.hwnd):
            gui.SetWindowPos(self.hwnd, wc.HWND_TOPMOST, 0, 0, 0, 0, wc.SWP_NOACTIVATE |
                             wc.SWP_SHOWWINDOW | wc.SWP_NOMOVE | wc.SWP_NOSIZE)

    def close(self):
        if self.bitmap:
            gui.SelectObject(self.dc, self.original)
            gui.DeleteObject(self.bitmap)
        gui.DeleteDC(self.dc)
        gui.DestroyWindow(self.hwnd)
        gui.UnregisterClass(self.atom, gui.GetModuleHandle(None))


class Spring:
    """苹果 HIG 风格二阶物理弹簧：可随时打断、无缝继承动量，静止后零开销。"""

    def __init__(self, value: float = 0.0, stiffness: float = 290.0, damping: float = 20.5,
                 eps: float = 0.004, v_eps: float = 0.04):
        self.value = self.target = float(value)
        self.velocity = 0.0
        self.stiffness = stiffness
        self.damping = damping
        self.eps = eps
        self.v_eps = v_eps

    @property
    def settled(self) -> bool:
        return self.value == self.target and self.velocity == 0.0

    def snap(self, value: float):
        self.value = self.target = float(value)
        self.velocity = 0.0

    def set(self, target: float, stiffness: float | None = None, damping: float | None = None):
        self.target = float(target)
        if stiffness is not None:
            self.stiffness = stiffness
        if damping is not None:
            self.damping = damping

    def kick(self, impulse: float):
        self.velocity += impulse

    def step(self, dt: float) -> float:
        if self.settled:
            return self.value
        dt = min(0.05, max(0.001, dt))
        steps = max(1, math.ceil(dt / (1.0 / 120.0)))
        sub = dt / steps
        for _ in range(steps):
            acc = self.stiffness * (self.target - self.value) - self.damping * self.velocity
            self.velocity += acc * sub
            self.value += self.velocity * sub
        if abs(self.target - self.value) <= self.eps and abs(self.velocity) <= self.v_eps:
            self.value = self.target
            self.velocity = 0.0
        return self.value


def ease(t: float) -> float:
    """苹果灵动岛风格阻尼缓动：起步轻快、末段极柔和落位。"""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    return 1.0 - (1.0 - t) ** 4.2


def ease_spring(t: float) -> float:
    """展开用克制物理弹簧曲线：带柔和弹性微弹后丝滑归位。"""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    return 1.0 - math.exp(-5.6 * t) * math.cos(4.4 * t)


def ease_close(t: float) -> float:
    """收起曲线：柔和减速收口。"""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    return t * t * (3.0 - 2.0 * t)


@lru_cache(maxsize=20)
def _shell_masks(size: int, radius: int, stroke: int) -> tuple[Image.Image, ...]:
    """4 倍采样仅发生在小母片半径变化时，明暗变化复用同一组轮廓。"""
    n, r, line = 4 * size, 4 * radius, 4 * stroke
    masks = []
    for inset, weight in ((0, 0), (0, line), (line, max(2, line // 2))):
        mask = Image.new('L', (n, n))
        ImageDraw.Draw(mask).rounded_rectangle(
            (inset, inset, n - 1 - inset, n - 1 - inset), max(0, r - inset),
            fill=None if weight else 255, outline=255, width=weight)
        masks.append(mask.resize((size, size), Image.Resampling.LANCZOS))
    return tuple(masks)


@lru_cache(maxsize=32)
def _shell_template(
    radius: int,
    stroke: int,
    fill_top: tuple[int, int, int, int],
    fill_bot: tuple[int, int, int, int],
    outline_top: tuple[int, int, int, int],
    outline_bot: tuple[int, int, int, int],
) -> tuple[Image.Image, int]:
    """外沿反光与内侧暗边分别合成，整个母片按用户选择的透明度裁切。"""
    edge = max(radius + stroke + 4, 8)
    size = edge * 2 + 4
    face, rim, inner = _shell_masks(size, radius, stroke)

    def gradient(top: tuple, bottom: tuple) -> Image.Image:
        # 收起时会略去母片中间数行，留一段相同颜色避免上下两半出现接缝。
        mid = tuple((a + b) // 2 for a, b in zip(top, bottom))
        sample = Image.new('RGBA', (1, 4))
        sample.putdata([top, mid, mid, bottom])
        column = sample.resize((1, size), Image.Resampling.BILINEAR)
        return column.resize((size, size), Image.Resampling.NEAREST)

    tpl = gradient(fill_top, fill_bot)
    highlight = gradient(outline_top, outline_bot)
    highlight.putalpha(ImageChops.multiply(highlight.getchannel('A'), rim))
    tpl.alpha_composite(highlight)
    tpl.paste((0, 0, 2, fill_top[3]), mask=inner)
    tpl.putalpha(ImageChops.multiply(tpl.getchannel('A'), face))
    return tpl, edge


def _build_shell(
    width: int,
    height: int,
    radius: int,
    stroke: int,
    fill_top: tuple[int, int, int, int],
    fill_bot: tuple[int, int, int, int],
    outline_top: tuple[int, int, int, int],
    outline_bot: tuple[int, int, int, int],
    glint_alpha: int,
) -> Image.Image:
    """九宫格四角保留原始采样，中间只拉伸像素相同的截面。"""
    w, h = max(4, width), max(4, height)
    r = max(2, min(radius, min(w, h) // 2))
    # 透明度按 8 级步长量化，避免弹簧的细微变化挤掉常用母片。
    q = lambda rgba: (rgba[0], rgba[1], rgba[2], (rgba[3] // 8) * 8)
    tpl, edge = _shell_template(r, stroke, q(fill_top), q(fill_bot), q(outline_top), q(outline_bot))
    tw, th = tpl.size
    ew = min(edge, w // 2)
    eh = min(edge, h // 2)
    out = Image.new('RGBA', (w, h), tpl.getpixel((edge, edge)))
    # 四角
    out.paste(tpl.crop((0, 0, ew, eh)), (0, 0))
    out.paste(tpl.crop((tw - ew, 0, tw, eh)), (w - ew, 0))
    out.paste(tpl.crop((0, th - eh, ew, th)), (0, h - eh))
    out.paste(tpl.crop((tw - ew, th - eh, tw, th)), (w - ew, h - eh))
    mid_w = w - 2 * ew
    mid_h = h - 2 * eh
    # 上下边
    if mid_w > 0:
        out.paste(tpl.crop((edge, 0, edge + 1, eh)).resize((mid_w, eh), Image.Resampling.NEAREST), (ew, 0))
        out.paste(tpl.crop((edge, th - eh, edge + 1, th)).resize((mid_w, eh), Image.Resampling.NEAREST), (ew, h - eh))
    # 左右边（1px 高水平截面，每行像素一致，NEAREST 零损且快 10x）
    if mid_h > 0:
        out.paste(tpl.crop((0, edge, ew, edge + 1)).resize((ew, mid_h), Image.Resampling.NEAREST), (0, eh))
        out.paste(tpl.crop((tw - ew, edge, tw, edge + 1)).resize((ew, mid_h), Image.Resampling.NEAREST), (w - ew, eh))
    span = (w - 2 * r - 6) // 4 * 4
    if span > 12 and glint_alpha > 4:
        glint_bar = _top_glint(span, stroke, (glint_alpha // 4) * 4)
        out.alpha_composite(glint_bar, ((w - span) // 2, stroke))
    return out


@lru_cache(maxsize=12)
def _glint_curve(thickness: int, alpha: int) -> Image.Image:
    h = thickness * 4
    mask = Image.new('L', (512, 3 * h))
    d = ImageDraw.Draw(mask)
    for x in range(mask.width):
        t = (2 * x / (mask.width - 1) - 1) ** 2
        y = round(h * (0.2 + 1.8 * t))
        d.line((x, y, x, y + h - 1), round(alpha * (1 - t) ** 3))
    return mask.resize((128, 3 * thickness), Image.Resampling.LANCZOS)


@lru_cache(maxsize=24)
def _top_glint(span: int, thickness: int, alpha: int) -> Image.Image:
    mask = _glint_curve(thickness, alpha)
    im = Image.new('RGBA', (span, mask.height), (243, 247, 255))
    im.putalpha(mask.resize(im.size, Image.Resampling.BILINEAR))
    return im


@lru_cache(maxsize=24)
def _aura_mask(width: int, height: int, radius: int, round_bottom: bool) -> Image.Image:
    """2x 抗锯齿光晕蒙版：展开态仅裁切顶圆角（复用同一张缓存），折叠态裁切全胶囊圆角。"""
    s = 2
    sw, sh = width * s, height * s
    r = max(0, min(radius * s, min(sw, sh) // 2))
    mask = Image.new('L', (sw, sh), 0)
    d = ImageDraw.Draw(mask)
    if round_bottom:
        d.rounded_rectangle((0, 0, sw - 1, sh - 1), r, fill=255)
    else:
        d.rounded_rectangle((0, 0, sw - 1, sh + r * 2), r, fill=255)
    return mask.resize((width, height), Image.Resampling.LANCZOS)


@lru_cache(maxsize=24)
def _clipped_aura(h: int, mood: str, gw: int, gh: int, radius: int, round_bottom: bool,
                  round_left: bool, strength_q: int = 21) -> Image.Image:
    """直接缓存已按圆角裁切并调好强度的情绪光晕贴片，动画期间 0 次整宽蒙版与拷贝。"""
    glow = aura_glow(h, mood)
    crop = glow.crop((0, 0, min(gw, glow.width), min(gh, glow.height)))
    cw, ch = crop.size
    if round_left:
        # 只裁切左端圆角（及折叠态底部圆角），右端留在光晕自然羽化区内
        full_mask = _aura_mask(cw + radius, ch, radius, round_bottom)
        mask = full_mask.crop((0, 0, cw, ch))
    elif round_bottom:
        full_mask = _aura_mask(cw + radius * 2, ch, radius, True)
        mask = full_mask.crop((radius, 0, radius + cw, ch))
    else:
        mask = None
    if mask is not None:
        clipped = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
        clipped.paste(crop, (0, 0), mask)
    else:
        clipped = crop
    strength = strength_q / 25.0
    if strength < 0.995:
        clipped = _tint_alpha(clipped, strength)
    return clipped


def _tint_alpha(im: Image.Image, factor: float) -> Image.Image:
    if factor >= 0.995:
        return im
    out = im.copy()
    out.putalpha(out.getchannel('A').point(lambda a: round(a * factor)))
    return out


@lru_cache(maxsize=32)
def _feather_strip(width: int, feather: int) -> Image.Image:
    """缓存底部羽化 Alpha 渐变条（纯 C 乘法合成，零 Python 像素循环）。"""
    col = Image.new('L', (1, feather), 255)
    vals = [round(255 * ((1.0 - y / max(1, feather)) ** 1.3)) for y in range(feather)]
    col.putdata(vals)
    return col.resize((width, feather), Image.Resampling.NEAREST)


def _soft_crop_body(body: Image.Image, width: int, visible_h: int, fade: float) -> Image.Image:
    """柔和底部羽化裁切，避免展开/收起时内容像闸刀一刀切；稳态零拷贝。"""
    clip_w = min(body.width, width)
    crop_h = min(body.height, visible_h)
    full_size = crop_h == body.height and clip_w == body.width
    if full_size and fade >= 0.995:
        return body
    left = (body.width - clip_w) // 2
    part = body.crop((left, 0, left + clip_w, crop_h)) if not full_size else body.copy()
    need_feather = crop_h < body.height and crop_h > 10
    if fade < 0.995 or need_feather:
        alpha = part.getchannel('A')
        if fade < 0.995:
            alpha = alpha.point(lambda a: round(a * fade))
        if need_feather:
            feather = min(16, crop_h // 2)
            start = crop_h - feather
            band = ImageChops.multiply(alpha.crop((0, start, clip_w, crop_h)), _feather_strip(clip_w, feather))
            alpha.paste(band, (0, start))
        part.putalpha(alpha)
    return part


def _mood_outline(mood: str, p: float, pulse: float) -> tuple[int, int, int, int]:
    boost = min(48, round(max(0.0, pulse) * 640))
    if mood == 'ok':
        return (117, 230, 156, round(88 + 16 * p + boost))
    if mood == 'near':
        return (138, 228, 179, round(72 + 16 * p + boost))
    if mood in ('code', 'area'):
        return (250, 215, 151, round(80 + 16 * p + boost))
    if mood == 'search':
        return (176, 204, 248, round(60 + 12 * p + boost))
    return (226, 221, 211, round(54 + 12 * p + boost))


def _lit_shell(width: int, height: int, h: int, radius: int, mood: str, gx: int,
               p: float, pulse: float, bg_alpha: float) -> Image.Image:
    stroke = max(1, round(h / 42))

    outline_top = _mood_outline(mood, p, pulse)
    outline_bot = (193, 206, 230, round(24 + 8 * p + max(0.0, pulse) * 140))
    # 透明度仅作用在黑曜石背景壳体，保证实景示意图、小地图、图标和文字始终 100% 清晰不透明
    bg_k = max(0.35, min(1.0, float(bg_alpha)))
    top_a = round((242 + 6 * p) * bg_k)
    bot_a = round((248 + 4 * p) * bg_k)
    fill_top = (9, 15, 15, top_a) if mood in ('ok', 'near') else (12, 13, 17, top_a)
    fill_bot = (3, 4, 7, bot_a)
    glint_a = min(64, round(28 + 8 * p + max(0.0, pulse) * 220))

    im = _build_shell(width, height, radius, stroke, fill_top, fill_bot, outline_top, outline_bot, glint_a)

    # 纵深呼吸情绪光晕：直接复用已裁切圆角且含强度的局部缓存贴片，省去每帧蒙版与拷贝
    if width > h + 4:
        glow = aura_glow(h, mood)
        gw = min(glow.width, max(1, width - gx))
        gh = min(glow.height, height)
        q_gh = gh if gh >= height or gh == glow.height else max(4, (gh // 4) * 4)
        strength_q = min(25, round(min(1.0, 0.84 + max(0.0, pulse) * 4.4) * 25))
        clipped = _clipped_aura(h, mood, gw, q_gh, radius, q_gh >= height, gx == 0, strength_q)
        im.alpha_composite(clipped, (gx, 0))
    return im


# 转向时仅箭头在动，收起态复用一张已合成光晕的底图，文字和进度不写入缓存。
_header_shell = lru_cache(maxsize=1)(_lit_shell)


@lru_cache(maxsize=16)
def _countdown(width: int, height: int, step: int, emerald: bool) -> Image.Image:
    # 先画在透明贴片上再合成，避免低透明度底槽直接挖穿黑色壳体。
    im = Image.new('RGBA', (width, height))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, width - 1, height - 1), height / 2, fill=(235, 241, 255, 24))
    fill = max(height, round(width * step / 100))
    color = (125, 233, 155, 136) if emerald else (238, 206, 142, 126)
    d.rounded_rectangle((0, 0, fill - 1, height - 1), height / 2, fill=color)
    return im


def _paste_clamped(dst: Image.Image, src: Image.Image, x: int, y: int):
    w, h = dst.size
    sw, sh = src.size
    x0 = max(0, -x)
    y0 = max(0, -y)
    x1 = min(sw, w - x)
    y1 = min(sh, h - y)
    if x1 <= x0 or y1 <= y0:
        return
    if x0 or y0 or x1 < sw or y1 < sh:
        src = src.crop((x0, y0, x1, y1))
    dst.alpha_composite(src, (max(0, x), max(0, y)))


def compose(
    head: Image.Image,
    body: Image.Image | None,
    progress: float,
    plain: bool,
    *,
    width_override: int | None = None,
    body_h_override: int | None = None,
    pulse: float = 0.0,
    mood: str = 'normal',
    prev_head: Image.Image | None = None,
    head_fade: float = 1.0,
    closing: bool = False,
    badge: Image.Image | None = None,
    text_layer: Image.Image | None = None,
    prev_text: Image.Image | None = None,
    minus_layer: Image.Image | None = None,
    centered_head: bool = False,
    hold_frac: float = 0.0,
    hold_emerald: bool = False,
    peek_rem: float | None = None,
    bg_alpha: float = 1.0,
    base_w_override: int | None = None,
) -> Image.Image:
    if plain and progress <= 0.001 and width_override is None and abs(pulse) < 0.002:
        if hold_frac <= 0.01:
            return head
        out = head.copy()
        ring = hold_ring(head.height, max(1, min(50, round(hold_frac * 50))), hold_emerald)
        _paste_clamped(out, ring, 0, 0)
        return out
    base_w = base_w_override if base_w_override is not None else head.width
    h = head.height
    p_raw = max(0.0, progress)
    p = min(1.0, p_raw)
    overshoot = max(0.0, p_raw - 1.0)
    body_h = body_h_override if body_h_override is not None else (body.height if body else 0)

    # 统一物理曲线同步驱动宽高：展开时宽度先舒展、高度跟进，同步享有温润 Q 弹微过冲，不再宽高打架
    if width_override is not None:
        width = max(h, round(width_override + overshoot * h * 0.42))
    else:
        width = base_w
        if body and p_raw > 0:
            w_t = 1.0 - (1.0 - p) ** 2.8 + overshoot * 0.52
            width += round((body.width - width) * w_t)

    height = h
    if body_h > 0 and p_raw > 0:
        # 在 28% 处与弹簧位移、速度连续衔接，避免跨过分段点时高度跳一截。
        h_t = p * (1 - max(0., 1 - p / .28) ** 2) + overshoot * .48
        height += round((body_h + h * 0.16) * h_t)

    # 呼吸脉冲：轻柔同步膨胀宽度与轻微高度，让灵动岛有真实的“呼吸肉感”
    if abs(pulse) > 0.002:
        width = max(h, width + round(pulse * h * 0.38))
        if p > 0.05:
            height = max(h, height + round(pulse * h * 0.14))

    # 圆角从纯圆胶囊（h/2）柔滑过渡到 Apple 大圆角卡片
    radius = min(min(width, height) // 2, round(h * (0.5 - 0.12 * p)))
    gx = max(0, (width - base_w) // 2) if centered_head else 0
    shell = (width, height, h, radius, mood, gx, p, pulse, bg_alpha)
    im = _header_shell(*shell).copy() if height == h and not pulse else _lit_shell(*shell)

    # 展开内容区：错峰柔滑浮现 + 底部羽化裁切
    if body and p > 0:
        fade = max(0.0, min(1.0, (p - 0.24) / 0.52)) if closing else max(0.0, min(1.0, (p - 0.12) / 0.52))
        if fade > 0:
            lift = round((1.0 - fade) * h * (0.14 if closing else 0.22))
            top = round(h * (1.02 + 0.10 * p)) + lift
            bottom = height - top - round(h * 0.10 * (1.0 - p))
            if bottom > 4:
                part = _soft_crop_body(body, width, bottom, fade)
                _paste_clamped(im, part, (width - part.width) // 2, top)
        # 展开态自动收起倒计时细线（底部极克制 1.5px 柔光条，提前提示剩余停留时间）
        if p > 0.98 and peek_rem is not None and peek_rem > 0.01:
            margin = max(radius, round(h * 0.56))
            track_w = width - 2 * margin
            if track_w > 24:
                bar_h = max(1, round(h * 0.034))
                bar = _countdown(track_w, bar_h, round(100 * min(1., peek_rem)), mood in ('ok', 'near'))
                im.alpha_composite(bar, (margin, height - max(4, round(h * .14))))

    # 顶部标题栏绘制：支持「徽章稳住、仅文字柔和交叉淡入」+「左锚定不漂移」
    if badge is not None:
        pad_l = round(h * (4.0 / HEAD_H))
        text_x = round(h * (46.0 / HEAD_H))
        if centered_head:
            offset_x = max(0, (width - base_w) // 2)
        else:
            offset_x = 0
        _paste_clamped(im, badge, offset_x + pad_l, 0)
        if hold_frac > 0.01:
            ring = hold_ring(badge.height, max(1, min(50, round(hold_frac * 50))), hold_emerald)
            _paste_clamped(im, ring, offset_x + pad_l, 0)
        if prev_text is not None and text_layer is not None and head_fade < 0.995:
            out_a = 1 - ease_close(head_fade / .5)
            in_a = ease_close((head_fade - .35) / .55)
            if out_a > 0:
                _paste_clamped(im, _tint_alpha(prev_text, out_a), offset_x + text_x, -round(head_fade * h * .15))
            if in_a > 0:
                _paste_clamped(im, _tint_alpha(text_layer, in_a), offset_x + text_x, round((1 - in_a) * h * .1))
        elif text_layer is not None:
            _paste_clamped(im, text_layer, offset_x + text_x, 0)
        if minus_layer is not None:
            mx = (offset_x + base_w - minus_layer.width) if centered_head else (width - minus_layer.width)
            _paste_clamped(im, minus_layer, mx, 0)
    else:
        # 兼容外部直接传整张 head/prev_head 调用 compose()
        def paste_head(layer: Image.Image, alpha: float, dy: int = 0):
            if alpha <= 0.01:
                return
            src = _tint_alpha(layer, alpha) if alpha < 0.995 else layer
            tx = (width - src.width) // 2 if centered_head else max(0, (width - src.width) // 2)
            _paste_clamped(im, src, tx, dy)

        if prev_head is not None and head_fade < 0.995:
            out_a = (1.0 - head_fade) ** 1.65
            in_a = ease(head_fade)
            paste_head(prev_head, out_a, -round(head_fade * h * 0.08))
            paste_head(head, in_a, round((1.0 - in_a) * h * 0.08))
        else:
            paste_head(head, 1.0)
    return im


def _shortest_angle(a: float, b: float) -> float:
    return ((b - a + 180.0) % 360.0) - 180.0


def _headline(text: str) -> str:
    return text.partition('   ')[0]


@lru_cache(maxsize=24)
def _minus_pill(extra: int, height: int, scale: float) -> Image.Image:
    """克制柔和的角落收起圆囊按钮，不喧宾夺主。"""
    im = Image.new('RGBA', (4 * extra, 4 * height))
    d = ImageDraw.Draw(im)
    cx, cy = round(im.width * .44), im.height // 2
    r = min(cx - 2, round(40 * scale))
    d.ellipse((cx - r, cy - r, cx + r - 1, cy + r - 1), fill=(255, 255, 255, 16),
              outline=(255, 255, 255, 30), width=max(2, round(3 * scale)))
    hw, hh = round(17 * scale), max(2, round(3 * scale))
    d.rounded_rectangle((cx - hw, cy - hh, cx + hw - 1, cy + hh - 1), hh, fill=(210, 214, 224, 210))
    return im.resize((extra, height), Image.Resampling.LANCZOS)


def _combine_head(badge: Image.Image, text_im: Image.Image | None, full_w: int, scale: float) -> Image.Image:
    """用已生成的徽章和文字层直接合成 head，避免重复调用 Island.header() 重测字体与重绘文字。"""
    if text_im is None:
        return badge
    im = Image.new('RGBA', (full_w, badge.height), (0, 0, 0, 0))
    im.paste(badge, (round(4 * scale), 0), badge)
    im.alpha_composite(text_im, (round(46 * scale), 0))
    return im


class Guide:
    def __init__(self, radar):
        self.r = radar
        self.surface = self.job = None
        self.head = self.body = self.key = self.content = None
        self.badge: Image.Image | None = None
        self.text_layer: Image.Image | None = None
        self.prev_text: Image.Image | None = None
        self.head_full_w = 0
        self.prev_head: Image.Image | None = None
        self.head_fade = 1.0
        self.head_fade_since = 0.0
        self.head_fade_dur = 0.18
        self.mood = 'normal'
        self.plain = False
        # 兼容外部测试直接读取 hud.level / hud.goal
        self.level = self.goal = 0.0
        # 呼吸感黄金调参：展开温润 Q 弹（~8% 柔和微过冲，~0.40s 落位），收起柔和利落（~0.24s）
        self.level_spring = Spring(0.0, stiffness=360.0, damping=23.5, eps=0.005, v_eps=0.045)
        self.width_spring = Spring(0.0, stiffness=370.0, damping=24.5, eps=0.8, v_eps=12.0)
        self.body_h_spring = Spring(0.0, stiffness=380.0, damping=26.0, eps=0.8, v_eps=12.0)
        self.pulse_spring = Spring(0.0, stiffness=340.0, damping=21.0, eps=0.004, v_eps=0.04)
        self.last_tick = 0.0
        self.last_map_body = 0.0
        self.last_map_fix = None
        self._city_loader: threading.Thread | None = None
        self._map_job = None
        # 方向箭头连续物理阻尼追踪
        self.shown_angle: float | None = None
        self.angle_target: float | None = None
        self.angle_vel = 0.0
        self._head_args: tuple | None = None
        self._preview_job = None
        self._preview_end = 0.0
        self._timer = _HiResTimer()
        self._frame_ms = _target_frame_ms()

    @property
    def bounds(self) -> Rect | None:
        return self.surface.bounds if self.surface else None

    def _cancel_preview(self):
        if self._preview_job is not None:
            try:
                self.r.root.after_cancel(self._preview_job)
            except Exception:
                pass
            self._preview_job = None
        self._preview_end = 0.0

    def hide(self):
        self._cancel_preview()
        self._timer.release()
        if self._map_job is not None:
            self.r.root.after_cancel(self._map_job)
            self._map_job = None
        if self.job is not None:
            self.r.root.after_cancel(self.job)
            self.job = None
        if self.surface and self.bounds:
            self.surface.pending = None
            if self.surface.anchor:
                gui.ReleaseCapture()
            gui.ShowWindow(self.surface.hwnd, wc.SW_HIDE)
            self.surface.bounds = None
        self.key = self.body = self.content = self.head = self.prev_head = None
        self.badge = self.text_layer = self.prev_text = None
        self.head_full_w = 0
        self.level = self.goal = 0.0
        self.level_spring.snap(0.0)
        self.width_spring.snap(0.0)
        self.body_h_spring.snap(0.0)
        self.pulse_spring.snap(0.0)
        self.head_fade = 1.0
        self.mood = 'normal'
        self.shown_angle = self.angle_target = None
        self.angle_vel = 0.0
        self._head_args = None
        self.last_map_body = 0.0
        self.last_map_fix = None

    def close(self):
        self.hide()
        _header_shell.cache_clear()
        if self.surface:
            self.surface.close()
            self.surface = None

    def pointer(self):
        surface = self.surface
        if not surface or surface.pending is None:
            return
        action, surface.pending = surface.pending, None
        r = self.r
        if not r.play.hwnd or not r.frame_rect or gui.GetForegroundWindow() != r.play.hwnd:
            return
        if action == 'menu':
            r.play.toggle()
        elif action in ('collapse', 'minimize'):
            if r.play.peek:
                r.play.collapse()
                r.update_guide()
            elif action == 'minimize':
                r.minimize()
        else:
            left, _, right, _ = surface.bounds
            r.pad.position = snap(r.frame_rect, *action, right - left)
            r.pad.save()
            self.reposition()

    def reposition(self) -> None:
        if not self._head_args:
            return
        pad = self.r.pad
        if self._head_args[0] != _island_scale(self.r.frame_rect, pad.position, pad.hud_scale):
            self.show(*self.key[:3])
        else:
            self.present()

    def _angle_animating(self) -> bool:
        if self.angle_target is None or self.shown_angle is None:
            return False
        return abs(_shortest_angle(self.shown_angle, self.angle_target)) > 0.6 or abs(self.angle_vel) > 8.0

    def _animating(self) -> bool:
        return (
            not self.level_spring.settled
            or not self.width_spring.settled
            or not self.body_h_spring.settled
            or not self.pulse_spring.settled
            or self.head_fade < 0.995
            or self._angle_animating()
        )

    def _minus_extra(self, base_w: int, scale: float) -> int:
        ui = Island(scale)
        p = ui.p
        extra = min(p(32), p(352) - base_w)
        return extra if extra >= p(22) else 0

    def _target_width(self) -> float:
        if not self._head_args or not self.head:
            return 0.0
        scale = self._head_args[0]
        if self.plain and not self.goal:
            return float(self.head.width)
        extra = self._minus_extra(self.head.width, scale)
        base_w = self.head.width + extra
        if self.goal > 0.5 and self.body:
            return float(max(base_w, self.body.width))
        return float(base_w)

    def _is_centered_anchor(self) -> bool:
        """默认位置和中段自定义位置对称展开，竖栏与边缘位置保持左锚定。"""
        pos = self.r.pad.position
        return pos is None or (pos != 'left' and 0.34 <= pos[0] <= 0.66)

    def _map_ready(self, ui: Island) -> bool:
        r = self.r
        if 'city' in vars(r) or not (r.fix and r.boxes):
            return True
        size, coeff, _, _ = ui.map_layout(r, ui.map_rows(r))
        if r.streets.tile_box(size, coeff) is not None:
            return True
        # 目标需要远景时提前解码底图。开图赶上加载时，主线程继续采样和显示方向。
        if self._city_loader is None:
            self._city_loader = threading.Thread(target=lambda: r.city, name='RadarMap', daemon=True)
            self._city_loader.start()
        return not self._city_loader.is_alive()

    def _resume_map(self) -> None:
        self._map_job = None
        if self.r.play.peek == 'map':
            self.r.update_guide()

    def _should_refresh_map_body(self, fix, now: float) -> bool:
        if self.body is None or self.last_map_fix is None:
            return True
        if not self.level_spring.settled:
            return False
        if now - self.last_map_body < 0.16:
            return False
        moved = math.hypot(fix.x - self.last_map_fix.x, fix.y - self.last_map_fix.y)
        turned = abs(_shortest_angle(self.last_map_fix.angle, fix.angle))
        return moved >= 2.0 or turned >= 3.0

    def guard_banner(self, interaction: bool = False) -> None:
        """识别早于本轮路线刷新，紧急让出横幅时不等收起动画的最后一帧。"""
        if not self.content or self.content[0] != 'area':
            return
        r = self.r
        near = r.fix and r.boxes and r.play.scene_distance(r.boxes[0][1]) <= 16
        if not (interaction or near or r.play.area_blocked()):
            return
        if r.play.peek == 'area':
            r.play.collapse()
        self.level = self.goal = 0.0
        self.level_spring.snap(0.0)
        self.body_h_spring.snap(0.0)
        self.body = self.content = None
        self.present(clear_banner=True)

    def _body_key(self, mode: str, scale: float, now: float) -> tuple:
        r = self.r
        if mode == 'area':
            return mode, scale, r.play.area_progress, r.pad.chests
        ids = () if mode == 'quest' else tuple(row[1] for row in r.boxes[:1 if mode == 'scene' else 3])
        fix_key = None
        if mode == 'map':
            fix_key = r.fix if self._should_refresh_map_body(r.fix, now) else self.last_map_fix
        device = r.play.active_device() if hasattr(r.play, 'active_device') else r.play.device
        return mode, scale, ids, r.atlas.entry, r.tracker.current, r.tracker.step, fix_key, device

    def show(self, text: str, dx: float, dy: float):
        r = self.r
        if not r.frame_rect or not r.play.hwnd or gui.GetForegroundWindow() != r.play.hwnd:
            self.hide()
            return
        self._cancel_preview()
        user_scale = getattr(r.pad, 'hud_scale', 1.0)
        scale = _island_scale(r.frame_rect, r.pad.position, user_scale)
        ui = Island(scale)
        mode = r.play.peek if r.play.peek in ('quest', 'area') or (r.fix and r.boxes) else None
        card = ui if scale >= .75 else Island(.75)
        if mode != 'area' and not self._map_ready(card) and mode == 'map':
            if self._map_job is None:
                self._map_job = r.root.after(12, self._resume_map)
            mode = None
        if not mode and self.content and self.content[0] == 'area':
            self.guard_banner()
        area = r.current_area() if text and r.play.mode != '仅箭头' and mode not in ('quest', 'area') else ''
        key = (text, dx, dy, r.frame_rect, area, scale)
        changed = key != self.key
        now = time.perf_counter()
        first_appear = self.bounds is None
        prev_text_str = self._head_args[1] if self._head_args else ''
        prev_mood = self.mood
        old_head = self.head
        old_text_layer = self.text_layer

        if changed:
            target_ang = math.degrees(math.atan2(dx, -dy)) % 360.0
            has_arrow = (
                math.hypot(dx, dy) >= 2
                and not text.startswith(('暂无目标', '定位中', '等待定位', '已记录', '已自动记录', '已撤销', '顺路跳过', '已补记'))
                and not text.endswith(('已记', '已收'))
            )
            if area and area != text and not text.startswith('您已进入 ') and not r.play.hint and not r.reward_active():
                text = area + ' · ' + text
            self.mood = header_mood(text, dx, dy)
            self._head_args = (scale, text, dx, dy)
            if has_arrow:
                if first_appear or self.shown_angle is None:
                    self.shown_angle = target_ang
                    self.angle_target = None
                    self.angle_vel = 0.0
                elif abs(_shortest_angle(self.shown_angle, target_ang)) >= 2.0:
                    self.angle_target = target_ang
                else:
                    self.shown_angle = target_ang
                    self.angle_target = None
                    self.angle_vel = 0.0
            else:
                self.shown_angle = self.angle_target = None
                self.angle_vel = 0.0
            badge, text_im, full_w, _ = ui.header_parts(text, dx, dy, self.shown_angle if has_arrow else None)
            self.badge = badge
            self.text_layer = text_im
            self.head_full_w = full_w
            self.head = _combine_head(badge, text_im, full_w, scale)
            self.plain = not text
            self.key = key

            # 非首次出现且标题/情绪发生实质变化：仅文字轻柔淡入 + 温润呼吸脉冲（徽章原地不动）
            if not first_appear and old_head is not None and not self.plain:
                if _headline(text) != _headline(prev_text_str):
                    self.prev_head = old_head
                    self.prev_text = old_text_layer
                    self.head_fade = 0.0
                    self.head_fade_since = now
                    if self.mood == 'ok':
                        self.pulse_spring.kick(1.05)
                    elif self.mood == 'near' and prev_mood != 'near':
                        self.pulse_spring.kick(0.62)
                    else:
                        self.pulse_spring.kick(0.38)
                elif self.mood == 'ok' and prev_mood != 'ok':
                    self.pulse_spring.kick(0.95)
                elif self.mood == 'near' and prev_mood != 'near':
                    self.pulse_spring.kick(0.55)

        if mode:
            content = self._body_key(mode, card.scale, now)
            if self.content != content:
                prev_body = self.body
                self.body = card.body(r, mode)
                self.content = content
                if mode == 'map':
                    self.last_map_body = now
                    self.last_map_fix = r.fix
                changed = True
                if self.body:
                    if self.level > 0.25 and prev_body is not None:
                        self.body_h_spring.set(float(self.body.height), stiffness=320.0, damping=24.0)
                    else:
                        self.body_h_spring.snap(float(self.body.height))

        goal = float(bool(mode and self.body))
        if goal != self.goal:
            opening = goal > self.goal
            self.goal = goal
            if opening:
                # 展开：温润饱满的 Apple 呼吸弹簧（~8% 柔和微过冲）+ 顺势柔光微脉冲
                self.level_spring.set(1.0, stiffness=360.0, damping=23.5)
                self.pulse_spring.kick(0.36)
                if self.body:
                    self.body_h_spring.snap(float(self.body.height))
            else:
                # 收起：柔和干脆归零
                self.level_spring.set(0.0, stiffness=480.0, damping=36.0)

        target_w = self._target_width()
        if first_appear or self.width_spring.value <= 0.0:
            self.width_spring.snap(target_w)
        elif abs(target_w - self.width_spring.target) >= 1.0:
            if self.goal > 0.5:
                self.width_spring.set(target_w, stiffness=370.0, damping=24.5)
            else:
                self.width_spring.set(target_w, stiffness=420.0, damping=30.0)

        if self._animating():
            if self.job is None:
                self._frame_ms = _target_frame_ms()
                self._timer.acquire()
                self.last_tick = now
                self.animate()
        elif changed and self.job is None:
            self.present()

    def animate(self):
        self.job = None
        now = time.perf_counter()
        dt = min(0.04, max(0.004, now - self.last_tick)) if self.last_tick else 0.012
        self.last_tick = now

        if not self.level_spring.settled:
            val = self.level_spring.step(dt)
            if self.goal == 0.0 and val < 0.0:
                val = 0.0
                self.level_spring.snap(0.0)
            self.level = val
            if self.level_spring.settled:
                self.level = self.goal
                if not self.goal:
                    self.body = self.content = None
                    self.body_h_spring.snap(0.0)
                    self.last_map_fix = None

        if not self.width_spring.settled:
            self.width_spring.step(dt)
        if not self.body_h_spring.settled:
            self.body_h_spring.step(dt)
        if not self.pulse_spring.settled:
            self.pulse_spring.step(dt)

        if self.head_fade < 1.0:
            self.head_fade = min(1.0, (now - self.head_fade_since) / self.head_fade_dur)
            if self.head_fade >= 1.0:
                self.prev_head = None
                self.prev_text = None

        if self._angle_animating() and self._head_args:
            sub_steps = max(1, math.ceil(dt / (1.0 / 120.0)))
            sub = dt / sub_steps
            ang = self.shown_angle
            vel = self.angle_vel
            for _ in range(sub_steps):
                err = _shortest_angle(ang, self.angle_target)
                vel += (300.0 * err - 26.0 * vel) * sub
                ang = (ang + vel * sub) % 360.0
            if abs(_shortest_angle(ang, self.angle_target)) <= 0.6 and abs(vel) <= 8.0:
                self.shown_angle = self.angle_target
                self.angle_target = None
                self.angle_vel = 0.0
            else:
                self.shown_angle = ang
                self.angle_vel = vel
            scale, text, dx, dy = self._head_args
            kind = icon_kind(text, dx, dy)
            self.badge = icon(round(HEAD_H * scale), round(self.shown_angle) % 360, kind)
            if self.plain:
                self.head = self.badge

        self.present()
        if self._animating():
            elapsed = (time.perf_counter() - now) * 1000.0
            delay = max(1, round(self._frame_ms - elapsed))
            self.job = self.r.root.after(delay, self.animate)
        else:
            self._timer.release()

    def layout(self):
        r = self.r
        scale, text, _, _ = self._head_args
        ui = Island(scale)
        p = ui.p
        if self.plain and not self.level and self.level_spring.settled:
            return self.head, None
        bg_alpha = max(0.55, min(1.0, float(getattr(r.pad, 'hud_alpha', 1.0))))
        if r.pad.position == 'left' and not self.level and self.level_spring.settled:
            mx, my, mw, mh = map_box(r.frame_rect)
            w = mx - r.frame_rect[0] - 2 * max(4, round(mw * .065))
            head_for_rail = _combine_head(self.badge, self.text_layer, self.head_full_w, scale) if self.badge else self.head
            frame = ui.rail(head_for_rail, text, w, mh, self.mood, bg_alpha=bg_alpha)
            return frame, (0, mh - p(25), w, mh)

        centered = self._is_centered_anchor()
        extra = self._minus_extra(self.head.width, scale)
        base_w = self.head.width + extra
        minus_alpha = 1.
        if centered and self.prev_head and self.prev_text and self.head_fade < 1:
            # 居中短标题不能一上来就用新锚点，否则淡出的长距离会撞上收起键。
            old_extra = self._minus_extra(self.prev_head.width, scale)
            old_w = self.prev_head.width + old_extra
            blend = ease_close((self.head_fade - .25) / .5)
            base_w = round(old_w + (base_w - old_w) * blend)
            if old_extra != extra:
                minus_alpha = ease_close(abs(2 * self.head_fade - 1))
                if self.head_fade < .5:
                    extra = old_extra
        minus_img = _tint_alpha(_minus_pill(extra, self.head.height, scale), minus_alpha) if extra else None
        w_override = round(self.width_spring.value) if self.width_spring.value > 0 else None
        bh_override = round(self.body_h_spring.value) if (self.body and self.body_h_spring.value > 0) else None
        hold_frac, hold_emerald = r.play.hold_progress() if hasattr(r.play, 'hold_progress') else (0.0, False)
        peek_rem = r.play.peek_remaining() if hasattr(r.play, 'peek_remaining') else None
        frame = compose(
            self.head,
            self.body,
            self.level,
            self.plain,
            width_override=w_override,
            body_h_override=bh_override,
            pulse=self.pulse_spring.value,
            mood=self.mood,
            prev_head=self.prev_head,
            head_fade=self.head_fade,
            closing=self.goal < self.level,
            badge=self.badge,
            text_layer=self.text_layer,
            prev_text=self.prev_text,
            minus_layer=minus_img,
            centered_head=centered,
            hold_frac=hold_frac,
            hold_emerald=hold_emerald,
            peek_rem=peek_rem,
            bg_alpha=bg_alpha,
            base_w_override=base_w,
        )
        if extra:
            right = (frame.width + base_w) // 2 if centered else frame.width
            minus = (right - extra, 0, right, self.head.height)
        else:
            minus = None
        return frame, minus

    def present(self, *, clear_banner: bool = False):
        if not self.r.play.hwnd or gui.GetForegroundWindow() != self.r.play.hwnd:
            self.hide()
            return
        if not self.surface:
            self.surface = Surface()
        held = self.surface.anchor or isinstance(self.surface.pending, tuple)
        if held and not clear_banner:
            return
        self.surface.set_passthrough(bool(getattr(self.r.pad, 'hud_lock', False)))
        frame, self.surface.minus = self.layout()
        base_h = self.head.height if self.head else 0
        # 拖动中仅缩回卡片，保持鼠标下的实际位置，松手再计算吸附。
        origin = self.bounds[:2] if held else place(self.r.frame_rect, frame.size, self.r.pad.position, base_h)
        self.surface.present(frame, origin)

    def preview_desktop(self, seconds: float = 3.2):
        """在当前主桌面弹出真实 Win32 灵动岛预览当前缩放、透明度与停靠位置，到期自动收起。"""
        r = self.r
        if r.play.hwnd and gui.GetForegroundWindow() == r.play.hwnd:
            return
        self._cancel_preview()
        sw = ct.windll.user32.GetSystemMetrics(0) or 1920
        sh = ct.windll.user32.GetSystemMetrics(1) or 1080
        screen_rect = (0, 0, sw, sh)
        user_scale = getattr(r.pad, 'hud_scale', 1.0)
        scale = _island_scale(screen_rect, r.pad.position, user_scale)
        ui = Island(scale)
        plain = r.pad.mode == '仅箭头'
        text = '' if plain else '旧港区 · 精工宝箱   沿街 36米 ↑4m'
        badge, text_im, full_w, _ = ui.header_parts(text, 18, -32, 28)
        head = _combine_head(badge, text_im, full_w, scale)
        extra = 0 if plain else self._minus_extra(head.width, scale)
        minus_img = _minus_pill(extra, head.height, scale) if extra else None
        base_head = head
        if extra:
            base_head = Image.new('RGBA', (head.width + extra, head.height), (0, 0, 0, 0))
            base_head.alpha_composite(head)
        if not self.surface:
            self.surface = Surface()
        self.surface.set_passthrough(True)
        bg_alpha = max(0.55, min(1.0, float(getattr(r.pad, 'hud_alpha', 1.0))))
        frame = compose(base_head, None, 0.0, plain, pulse=0.05, mood='normal',
                        badge=badge, text_layer=text_im, minus_layer=minus_img, bg_alpha=bg_alpha)
        left, top = place(screen_rect, frame.size, r.pad.position, head.height)
        self.surface.present(frame, (left, top))
        self._preview_end = time.monotonic() + max(1.0, seconds)

        def finish():
            self._preview_job = None
            if r.play.hwnd and gui.GetForegroundWindow() == r.play.hwnd:
                return
            if self.surface and self.bounds:
                gui.ShowWindow(self.surface.hwnd, wc.SW_HIDE)
                self.surface.bounds = None
            self._preview_end = 0.0

        self._preview_job = r.root.after(round(max(1.0, seconds) * 1000), finish)
