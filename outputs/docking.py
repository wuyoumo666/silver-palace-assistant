"""把桌面悬浮栏和游戏提示锚定到同一块小地图。"""
from capture import map_box, Rect

Position = tuple[float,float] | str | None


def snap(frame: Rect, left: int, top: int) -> Position:
    x,y,w,h = frame
    mx,my,mw,mh = map_box(frame)
    if top < my+mh+round(mh*.35):
        if left < mx+mw*.45:
            return 'left'
        if left < mx+mw+2*max(4,round(mw*.065)):
            return None
    return max(0,min(1,(left-x)/w)),max(0,min(1,(top-y)/h))


def place(frame: Rect, size: tuple[int,int], position: Position, base_h: int = 0) -> tuple[int,int]:
    x,y,w,h = frame
    mx,my,mw,mh = map_box(frame)
    width,height = size
    gap = max(4,round(mw*.065))
    if position=='left':
        left,top = mx-width-gap,my
        if left<x:
            left,top = mx,my+mh+gap
    elif position is None:
        left,top = mx+mw+gap,my
    else:
        left = x+round(position[0]*w)
        if base_h>0 and position[1]>=.62 and height>base_h:
            bottom = min(y+h, y+round(position[1]*h)+base_h)
            top = bottom-height
        else:
            top = y+round(position[1]*h)
    left = max(x,min(left,x+w-width))
    top = max(y,min(top,y+h-height))
    if left<mx+mw and top<my+mh and left+width>mx and top+height>my:
        left = mx+mw+gap
    return left,top
