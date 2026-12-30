"""桌面悬浮栏和游戏提示共用停靠位置。"""
from capture import map_box, Rect

Position = tuple[float,float] | str | None


def banner_top(frame: Rect) -> int:
    """横幅相对顶沿的位置。小地图和横幅共用游戏缩放，向下取整留出舍入余量。"""
    _,_,w,h = frame
    side = map_box(frame)[2]
    return min(round(60*min(w/1920,h/1080)),side*60//192)


def snap(frame: Rect, left: int, top: int, width: int = 0) -> Position:
    x,y,w,h = frame
    center = (left+width/2-x)/w
    if top < y+80*min(w/1920,h/1080) and .34 <= center <= .66:
        return None
    mx,my,mw,mh = map_box(frame)
    if top < my+mh+round(mh*.35) and left < mx+mw*.45:
        return 'left'
    return max(0,min(1,(left-x)/w)),max(0,min(1,(top-y)/h))


def place(frame: Rect, size: tuple[int,int], position: Position, base_h: int = 0,
          *, in_game: bool = True) -> tuple[int,int]:
    x,y,w,h = frame
    width,height = size
    if position is None:
        margin = round(10*min(w/1920,h/1080))
        if in_game:
            safe = banner_top(frame)
            head = base_h or (height if height <= safe else 0)
            margin = max(0,min(margin,safe-head))
        return x+(w-width)//2,y+margin

    mx,my,mw,mh = map_box(frame)
    gap = max(4,round(mw*.065))
    if position=='left':
        left,top = mx-width-gap,my
        if left<x:
            left,top = mx,my+mh+gap
    else:
        left = x+round(position[0]*w)
        if base_h>0 and position[1]>=.62 and height>base_h:
            bottom = min(y+h, y+round(position[1]*h)+base_h)
            top = bottom-height
        else:
            top = y+round(position[1]*h)
    left = max(x,min(left,x+w-width))
    top = max(y,min(top,y+h-height))
    # 右上角的 [H] 图鉴键伸出小地图；保留地图右下方的自由摆放空间。
    clear = mx+mw+round(mw*.45)
    on_map = left<mx+mw and top<my+mh and left+width>mx and top+height>my
    on_h = left<clear and left+width>mx+mw and top<my+mh*.45 and top+height>my-mh*.15
    if on_map or (in_game and on_h):
        left = min(clear if in_game else mx+mw+gap,x+w-width)
    return left,top
