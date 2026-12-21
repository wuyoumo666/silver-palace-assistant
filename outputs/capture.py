import ctypes
from collections.abc import Iterator
import win32gui as gui
import win32ui
from PIL import Image
from locator import compass

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

Rect = tuple[int,int,int,int]
_centered: tuple[int,int,int] | None = None


def bounds(w: int,h: int,centered: bool) -> Rect:
    if not centered:
        return 0,0,w,h
    width,height = min(w,round(h*16/9)),min(h,round(w*9/16))
    return (w-width)//2,(h-height)//2,width,height


def hud_bounds(hwnd: int,w: int,h: int) -> Rect:
    return bounds(w,h,_centered==(hwnd,w,h))


def map_box(rect: Rect) -> Rect:
    x,y,w,h = rect
    s = min(w/1920,h/1080)
    side = round(192*s)
    return x+round(95*s),y+round(47*s),side,side


def screenshot_maps(image: Image.Image) -> Iterator[Image.Image]:
    if image.width==image.height:
        yield image.resize((192,192)).convert('RGB')
        return
    for rect in dict.fromkeys(bounds(*image.size,b) for b in (False,True)):
        x,y,w,h = map_box(rect)
        yield image.crop((x,y,x+w,y+h)).resize((192,192)).convert('RGB')


def read_map(hwnd: int,w: int,h: int) -> Image.Image | None:
    global _centered
    # 只试两处小地图，不读整屏。用罗盘判断贴边或居中，菜单遮挡时保留上次布局。
    key = hwnd,w,h
    current = _centered==key
    rect = bounds(w,h,current)
    x,y,width,height = map_box(rect)
    image = read_region(hwnd,(x,y),(width,height),(192,192))
    other = bounds(w,h,not current)
    if image is None or other==rect or compass(image.convert('L')) is not None:
        return image
    x,y,width,height = map_box(other)
    alternate = read_region(hwnd,(x,y),(width,height),(192,192))
    if alternate is None:
        return None
    if compass(alternate.convert('L')) is not None:
        _centered = None if current else key
        return alternate
    return image


def game():
    hwnd = gui.GetForegroundWindow()
    if not hwnd or gui.GetClassName(hwnd) != 'UnrealWindow':
        return None
    if gui.GetWindowText(hwnd).strip().lower() != 'silverpalace' or gui.IsIconic(hwnd):
        return None
    _, _, width, height = gui.GetClientRect(hwnd)
    scale = min(width / 1920, height / 1080)
    if scale < .44:
        return None
    return hwnd,width,height,scale


def capture(prompt: bool = False, *, reward: bool = False) -> Image.Image | None:
    window = game()
    if not window:
        return None
    hwnd,width,height,scale = window
    if not prompt and not reward:
        return read_map(hwnd,width,height)
    left,top,width,height = hud_bounds(hwnd,width,height)
    unit = scale * 1.2
    if reward:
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
    hdc = gui.GetDC(0)
    src = win32ui.CreateDCFromHandle(hdc)
    dst = src.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    try:
        bitmap.CreateCompatibleBitmap(src, *size)
        dst.SelectObject(bitmap)
        dst.BitBlt((0, 0), size, src, (x, y), 0x00CC0020)
        raw = bitmap.GetBitmapBits(True)
        if gui.GetForegroundWindow()!=hwnd:
            return None
        im = Image.frombytes('RGB', size, raw, 'raw', 'BGRX')
        for a,b,c,d in covers:
            im.paste('black',(a-x,b-y,c-x,d-y))
        return im.resize(out)
    finally:
        dst.DeleteDC()
        gui.ReleaseDC(0, hdc)
        gui.DeleteObject(bitmap.GetHandle())


def task_regions(covers,include_safe=False) -> list[Image.Image]|None:
    window = game()
    if not window:
        return None
    hwnd,w,h,s = window
    left,top,w,h = hud_bounds(hwnd,w,h)
    boxes = ((10*s,240*s,528,360),(w/2-380*s,60*s,760,380),
             (w-404*s,h/2-255*s,340,474))
    if include_safe:
        boxes += ((w/2+36*s,h/2-88*s,325,218),)
    parts = []
    for x,y,width,height in boxes:
        size = round(width*s),round(height*s)
        im = read_region(hwnd,(left+round(x),top+round(y)),size,(width,height),covers)
        if im is None:
            return None
        parts.append(im.convert('L'))
    return parts
