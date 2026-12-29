import ctypes
import time
from contextlib import ExitStack
import numpy as np
from collections.abc import Iterator
import win32gui as gui
import win32ui
from PIL import Image
from locator import compass, X, Y

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

Rect = tuple[int,int,int,int]
_centered: tuple[int,int,int] | None = None
_scale_key: tuple[int,int,int] | None = None
_ratio = 1.
_next_fit = 0.


def bounds(w: int,h: int,centered: bool) -> Rect:
    if not centered:
        return 0,0,w,h
    width,height = min(w,round(h*16/9)),min(h,round(w*9/16))
    return (w-width)//2,(h-height)//2,width,height


def hud_bounds(hwnd: int,w: int,h: int) -> Rect:
    return bounds(w,h,_centered==(hwnd,w,h))


def map_box(rect: Rect, ratio: float | None = None) -> Rect:
    x,y,w,h = rect
    s = min(w/1920,h/1080) * (_ratio if ratio is None else ratio)
    side = round(192*s)
    return x+round(95*s),y+round(47*s),side,side


def capture_problem(frame: Image.Image) -> str:
    """只看小地图区域。普通暗景、亮景和低对比度但仍有细节的图像不报警。"""
    hist = frame.convert('L').histogram()
    total = frame.width * frame.height
    if sum(hist[:9]) >= total * .985:
        return '黑屏'
    if sum(hist[245:]) >= total * .96 or sum(hist[:5]+hist[251:]) >= total * .99:
        return '曝光异常'
    return ''


def hdr_enabled() -> bool | None:
    """通过 Windows DisplayConfig 查询当前活动显示器是否开启了 HDR。"""
    try:
        user32 = ctypes.windll.user32
        paths_count, modes_count = ctypes.c_uint32(), ctypes.c_uint32()
        if user32.GetDisplayConfigBufferSizes(2, ctypes.byref(paths_count), ctypes.byref(modes_count)) != 0:
            return None
        if paths_count.value == 0:
            return False
        paths = (ctypes.c_ubyte * (72 * paths_count.value))()
        modes = (ctypes.c_ubyte * (64 * max(1, modes_count.value)))()
        if user32.QueryDisplayConfig(2, ctypes.byref(paths_count), paths, ctypes.byref(modes_count), modes, None) != 0:
            return None

        class _ColorInfo(ctypes.Structure):
            _fields_ = [
                ('type', ctypes.c_uint32),
                ('size', ctypes.c_uint32),
                ('adapter_low', ctypes.c_uint32),
                ('adapter_high', ctypes.c_int32),
                ('target_id', ctypes.c_uint32),
                ('value', ctypes.c_uint32),
                ('encoding', ctypes.c_uint32),
                ('bits', ctypes.c_uint32),
            ]

        raw = bytes(paths)
        checked = False
        for i in range(paths_count.value):
            off = i * 72 + 20
            adapter_low = int.from_bytes(raw[off:off+4], 'little')
            adapter_high = int.from_bytes(raw[off+4:off+8], 'little', signed=True)
            target_id = int.from_bytes(raw[off+8:off+12], 'little')
            info = _ColorInfo(9, ctypes.sizeof(_ColorInfo), adapter_low, adapter_high, target_id, 0, 0, 0)
            if user32.DisplayConfigGetDeviceInfo(ctypes.byref(info)) == 0:
                checked = True
                if info.value & 2:
                    return True
        return False if checked else None
    except (OSError, AttributeError, ValueError):
        return None


def rim_score(frame: Image.Image) -> float:
    # 只比较半径 81 的金边与内沿。外侧是变化的街景，遇到天空时比金边还亮。
    gray = frame if frame.mode=='L' else frame.convert('L')
    low,high = gray.getextrema()
    ring = np.asarray(gray,np.float32)[Y[:,[11,12,14]],X[:,[11,12,14]]]
    if 32 <= high-low < 144:
        ring *= 200 / (high-low)
    # 低分辨率时边缘会落在两个采样点之间。
    inner = .75*ring[:,1] + .25*ring[:,0]
    return float(np.median(ring[:,2]-inner) - .4*ring[:,2].std())


def fit_map(image: Image.Image, rect: Rect, origin=(0,0)) -> tuple[float,Image.Image] | None:
    gray = image.convert('L')
    best = 9.
    result = None
    for percent in range(80,121):
        ratio = percent/100
        x,y,side,_ = map_box(rect,ratio)
        x,y = x-origin[0],y-origin[1]
        box = (x,y,x+side,y+side)
        frame = gray.resize((192,192),box=box)
        score = rim_score(frame)
        if score > best and compass(frame) is not None:
            best = score
            result = ratio,box
    if result:
        return result[0],image.resize((192,192),box=result[1])


def screenshot_maps(image: Image.Image) -> Iterator[Image.Image]:
    if image.width==image.height:
        yield image.resize((192,192)).convert('RGB')
        return
    rects = dict.fromkeys(bounds(*image.size,b) for b in (False,True))
    for rect in rects:
        x,y,w,h = map_box(rect,1.)
        default = image.crop((x,y,x+w,y+h)).resize((192,192)).convert('RGB')
        if rim_score(default) < 10:
            hit = fit_map(image,rect)
            if hit and hit[0]!=1:
                yield hit[1].convert('RGB')
        yield default


def read_map(hwnd: int,w: int,h: int) -> Image.Image | None:
    global _centered, _scale_key, _ratio, _next_fit
    key = hwnd,w,h
    if key != _scale_key:
        _scale_key, _ratio, _next_fit = key, 1., 0.
    current = _centered==key
    rects = dict.fromkeys(bounds(w,h,b) for b in (current,not current))
    fallback = None
    for rect in rects:
        x,y,width,height = map_box(rect,_ratio)
        image = read_region(hwnd,(x,y),(width,height),(192,192))
        if image is None:
            return None
        gray = image.convert('L')
        if compass(gray) is not None:
            if rim_score(gray) >= 10:
                _centered = key if rect[:2]!=(0,0) else None
                return image
            fallback = image
        if fallback is None:
            fallback = image
    # 仅读取覆盖 80% 至 120% 候选位置的小地图区域。菜单或遮挡时限制重试频率。
    now = time.monotonic()
    if now >= _next_fit:
        _next_fit = now + .8
        for rect in rects:
            x,y,_,_ = map_box(rect,.8)
            right,bottom,side,_ = map_box(rect,1.2)
            size = right+side-x,bottom+side-y
            area = read_region(hwnd,(x,y),size,size)
            if area is None:
                return None
            hit = fit_map(area,rect,(x,y))
            if hit:
                _ratio, image = hit
                _centered = key if rect[:2]!=(0,0) else None
                return image
    return fallback


def game_window(hwnd: int, windows=gui) -> bool:
    if not hwnd or windows.GetClassName(hwnd) != 'UnrealWindow':
        return False
    title = ''.join(windows.GetWindowText(hwnd).casefold().split())
    return title in ('silverpalace','白银之城','白银之城（国服）','白银之城(国服)','白银之城国服')


def game():
    hwnd = gui.GetForegroundWindow()
    if not game_window(hwnd,gui) or gui.IsIconic(hwnd):
        return None
    _, _, width, height = gui.GetClientRect(hwnd)
    scale = min(width / 1920, height / 1080)
    if scale < .44:
        return None
    return hwnd,width,height,scale


def capture(prompt: bool = False, wide: bool = False, *, reward: bool = False) -> Image.Image | None:
    window = game()
    if not window:
        return None
    hwnd,width,height,scale = window
    if not prompt and not reward:
        return read_map(hwnd,width,height)
    left,top,width,height = hud_bounds(hwnd,width,height)
    unit = scale * 1.2
    if wide:
        # 截取一次即涵盖所有候选尺度，避免把先后两帧拼成一次开箱。
        ox,oy,ow,oh = (-150,-252,86,475) if reward else (57,-64,144,176)
        pos = (width if reward else width//2)+round(ox*unit), height//2+round(oy*unit)
        size, out = (round(ow*unit), round(oh*unit)), (ow,oh)
    elif reward:
        pos = width - round(124*unit), height//2 - round(210*unit)
        size, out = (round(42*unit), round(395*unit)), (42, 395)
    else:
        pos = width//2 + round(75*unit), height//2 - round(51*unit)
        size, out = (round(88*unit), round(142*unit)), (88, 142)
    return read_region(hwnd,(left+pos[0],top+pos[1]),size,out)


def read_region(hwnd,pos,size,out,covers=()):
    if gui.GetForegroundWindow()!=hwnd:
        return None
    x, y = gui.ClientToScreen(hwnd, pos)
    with ExitStack() as release:
        hdc = gui.GetDC(0)
        release.callback(gui.ReleaseDC,0,hdc)
        src = win32ui.CreateDCFromHandle(hdc)
        dst = src.CreateCompatibleDC()
        release.callback(dst.DeleteDC)
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(src, *size)
        # 创建成功才有可删除的句柄。先换回原位图，再释放选入的位图。
        release.callback(gui.DeleteObject,bitmap.GetHandle())
        original = dst.SelectObject(bitmap)
        release.callback(dst.SelectObject,original)
        if gui.GetForegroundWindow()!=hwnd:
            return None
        dst.BitBlt((0, 0), size, src, (x, y), 0x00CC0020)
        raw = bitmap.GetBitmapBits(True)
    if gui.GetForegroundWindow()!=hwnd:
        return None
    im = Image.frombytes('RGB', size, raw, 'raw', 'BGRX')
    for a,b,c,d in covers:
        im.paste('black',(a-x,b-y,c-x,d-y))
    return im if im.size==out else im.resize(out)


def chest_scene(focus: int, covers) -> Image.Image | None:
    window = game()
    if not window or window[0]!=focus:
        return None
    hwnd,w,h,_ = window
    # 只在箱子附近取中央局部。避开助手自己弹出的实景参考图。
    pos = round(w*.29),round(h*.26)
    size = round(w*.42),round(h*.48)
    x,y = gui.ClientToScreen(hwnd,pos)
    if any(a<x+size[0] and b<y+size[1] and c>x and d>y for a,b,c,d in covers):
        return None
    return read_region(hwnd,pos,size,(262,185))


def task_regions(covers,include_safe=False,*,skip: tuple[int,...]=()) -> list[Image.Image | None] | None:
    window = game()
    if not window:
        return None
    hwnd,w,h,s = window
    if _scale_key == (hwnd,w,h):
        s *= _ratio
    left,top,w,h = hud_bounds(hwnd,w,h)
    boxes = ((10*s,240*s,528,360),(w/2-380*s,60*s,760,380),
             (w-404*s,h/2-255*s,340,474))
    if include_safe:
        boxes += ((w/2+36*s,h/2-88*s,325,218),)
    parts = []
    for index,(x,y,width,height) in enumerate(boxes):
        # 保留原槽位，奖励和交互始终按第 2、3 区处理。整帧 None 仍表示采集失败。
        if index in skip:
            parts.append(None)
            continue
        x,y = max(0,min(w-1,round(x))),max(0,min(h-1,round(y)))
        size = min(w-x,max(1,round(width*s))),min(h-y,max(1,round(height*s)))
        im = read_region(hwnd,(left+x,top+y),size,(width,height),covers)
        if im is None:
            return None
        parts.append(im.convert('L'))
    return parts
