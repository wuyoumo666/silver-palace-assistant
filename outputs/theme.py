"""白银之城 · Cult UI 风格双主题（纯净浅色 / 极简深色）与柔和抗锯齿渲染原语。"""
from collections import OrderedDict
from functools import lru_cache
import math
from PIL import Image, ImageDraw, ImageTk

THEMES = ('light', 'dark')

PALETTES: dict[str, dict[str, str | tuple]] = {
    'light': {
        'mode': 'light',
        'bg': '#f4f4f6',
        'side': '#f8f8fa',
        'panel': '#ffffff',
        'panel_bot': '#fbfbfc',
        'panel_hi': '#ffffff',
        'tile': '#f1f1f5',
        'tile_bot': '#ececf1',
        'tile_hi': '#e6e6ec',
        'slot': '#eaeaeff0'[:7],  # '#eaeaef'
        'active': '#ffffff',
        'active_bot': '#fafafc',
        'active_edge': '#d8d8e0',
        'gold_bg': '#f7f5f0',
        'gold_bot': '#f2efe8',
        'gold_edge': '#e2dacb',
        'warn_bg': '#fef2f2',
        'warn_bot': '#fde8e8',
        'warn_fg': '#b91c1c',
        'warn_edge': '#f5c2c2',
        'border': '#e4e4ea',
        'border_bot': '#dcdce3',
        'border_hi': '#d4d4dc',
        'edge': '#e8e8ee',
        'row_alt': '#f7f7fa',
        'text': '#18181b',
        'dim': '#585862',
        'muted': '#71717a',
        'accent': '#18181b',
        'mint': '#059669',
        'mint_hi': '#047857',
        'gold': '#b45309',
        'gold_hi': '#92400e',
        'ink': '#fafafa',
        'purple': '#7c3aed',
        'shell_top': '#ffffff',
        'shell_bot': '#f9f9fb',
        'shell_out': '#dcdce2',
        'shell_out_live': '#b8b8c4',
        'shell_out_bot': '#d0d0d8',
        'shell_glint': (255, 255, 255, 190),
        'circle_bg': '#f0f0f4',
        'circle_fg': '#71717a',
        'header_top': '#ffffff',
        'header_bot': '#f9f9fb',
        'header_line': '#e6e6ec',
        'hover_fill': (24, 24, 27, 10),
        'hover_edge': (24, 24, 27, 52),
        'select_fill': (24, 24, 27, 14),
        'select_edge': (24, 24, 27, 155),
        'img_border': (24, 24, 27, 28),
        'floor_bg': '#151519',
        'primary_top': '#242429',
        'primary_bot': '#141417',
        'primary_edge': '#34343b',
        'primary_edge_bot': '#111114',
        'primary_glint': (255, 255, 255, 58),
        'on_top': '#ffffff',
        'on_bot': '#f9f9fb',
        'on_fg': '#18181b',
        'on_edge': '#d4d4dc',
        'on_edge_bot': '#c8c8d2',
        'on_glint': (255, 255, 255, 180),
        'btn_top': '#f3f3f6',
        'btn_bot': '#ececf0',
        'btn_edge': '#e3e3e9',
        'btn_edge_bot': '#d9d9e1',
        'btn_glint': (255, 255, 255, 160),
        'switch_on': '#18181b',
        'switch_off': '#d8d8e0',
        'switch_knob_on': '#ffffff',
        'switch_knob_off': '#ffffff',
        'icon_display': '#3b82f6',
        'icon_map': '#3b82f6',
        'icon_book': '#8b5cf6',
        'icon_pad': '#10b981',
        'icon_gear': '#64748b',
        'icon_cam': '#18181b',
        'icon_warn': '#d97706',
        'div_line': (24, 24, 27),
        'shadow_rgba': (24, 24, 27, 22),
    },
    'dark': {
        'mode': 'dark',
        'bg': '#16171b',
        'side': '#191a1f',
        'panel': '#1f2026',
        'panel_bot': '#1c1d23',
        'panel_hi': '#25262e',
        'tile': '#262830',
        'tile_bot': '#22242c',
        'tile_hi': '#2e303a',
        'slot': '#141519',
        'active': '#2c2924',
        'active_bot': '#26231f',
        'active_edge': '#5c5242',
        'gold_bg': '#29251f',
        'gold_bot': '#23201b',
        'gold_edge': '#5c503e',
        'warn_bg': '#302325',
        'warn_bot': '#291e20',
        'warn_fg': '#dfb0aa',
        'warn_edge': '#5d3e42',
        'border': '#2b2d36',
        'border_bot': '#23252d',
        'border_hi': '#393b46',
        'edge': '#262830',
        'row_alt': '#1b1c21',
        'text': '#e5e3de',
        'dim': '#bcbab5',
        'muted': '#999792',
        'accent': '#d9c298',
        'mint': '#cfc9be',
        'mint_hi': '#e8e2d5',
        'gold': '#d9c298',
        'gold_hi': '#efe3cc',
        'ink': '#1e1b16',
        'purple': '#b2a6cf',
        'shell_top': '#212229',
        'shell_bot': '#191a20',
        'shell_out': '#353742',
        'shell_out_live': '#6c5e48',
        'shell_out_bot': '#262830',
        'shell_glint': (229, 227, 222, 26),
        'circle_bg': '#272932',
        'circle_fg': '#a6a39c',
        'header_top': '#1e1f25',
        'header_bot': '#18191e',
        'header_line': '#282a33',
        'hover_fill': (229, 227, 222, 10),
        'hover_edge': (217, 194, 152, 68),
        'select_fill': (217, 194, 152, 18),
        'select_edge': (217, 194, 152, 175),
        'img_border': (217, 194, 152, 42),
        'floor_bg': '#141519',
        'primary_top': '#d9c298',
        'primary_bot': '#c4aa7e',
        'primary_edge': '#e6d5b4',
        'primary_edge_bot': '#a88e64',
        'primary_glint': (255, 250, 238, 72),
        'on_top': '#302c26',
        'on_bot': '#292520',
        'on_fg': '#e8dec9',
        'on_edge': '#5c5242',
        'on_edge_bot': '#433b30',
        'on_glint': (239, 227, 204, 24),
        'btn_top': '#262830',
        'btn_bot': '#21232b',
        'btn_edge': '#333540',
        'btn_edge_bot': '#282a33',
        'btn_glint': (229, 227, 222, 16),
        'switch_on': '#d9c298',
        'switch_off': '#2c2e38',
        'switch_knob_on': '#1e1b16',
        'switch_knob_off': '#7d7b76',
        'icon_display': '#d9c298',
        'icon_map': '#d9c298',
        'icon_book': '#b2a6cf',
        'icon_pad': '#cfc9be',
        'icon_gear': '#999792',
        'icon_cam': '#d9c298',
        'icon_warn': '#d9c298',
        'div_line': (217, 194, 152),
        'shadow_rgba': (10, 10, 14, 90),
    },
}

# 模块级默认兼容常量（默认对应柔雾深灰香槟金主题）
_CUR = PALETTES['dark']
BG = _CUR['bg']
SIDE = _CUR['side']
PANEL = _CUR['panel']
PANEL_HI = _CUR['panel_hi']
TILE = _CUR['tile']
TILE_HI = _CUR['tile_hi']
SLOT = _CUR['slot']
ACTIVE = _CUR['active']
ACTIVE_EDGE = _CUR['active_edge']
GOLD_BG = _CUR['gold_bg']
GOLD_EDGE = _CUR['gold_edge']
WARN_BG = _CUR['warn_bg']
WARN_FG = _CUR['warn_fg']
WARN_EDGE = _CUR['warn_edge']
BORDER = _CUR['border']
BORDER_HI = _CUR['border_hi']
EDGE = _CUR['edge']
TEXT = _CUR['text']
DIM = _CUR['dim']
MUTED = _CUR['muted']
MINT = _CUR['mint']
MINT_HI = _CUR['mint_hi']
GOLD = _CUR['gold']
GOLD_HI = _CUR['gold_hi']
INK = _CUR['ink']
PURPLE = _CUR['purple']


def palette(mode: str = 'dark') -> dict[str, str | tuple]:
    return PALETTES['light' if mode == 'light' else 'dark']


def _rgba(color: str | tuple | None, alpha: int = 255) -> tuple[int, int, int, int] | None:
    if color is None:
        return None
    if isinstance(color, tuple):
        return color if len(color) == 4 else (*color, alpha)
    h = color.lstrip('#')
    if len(h) == 6:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha
    if len(h) == 8:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16)
    raise ValueError(color)


def _blend(a: tuple[int, int, int, int], b: tuple[int, int, int, int], t: float) -> tuple[int, int, int, int]:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _over(base: tuple[int, int, int, int], top: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    a = top[3] / 255.0
    r = round(base[0] * (1 - a) + top[0] * a)
    g = round(base[1] * (1 - a) + top[1] * a)
    b = round(base[2] * (1 - a) + top[2] * a)
    out_a = min(255, round(base[3] + (255 - base[3]) * a))
    return r, g, b, out_a


def _draw_grad_border(
    im: Image.Image,
    sr: int,
    top_col: tuple[int, int, int, int],
    bot_col: tuple[int, int, int, int],
    width: int,
    inset: int = 0,
):
    sw, sh = im.size
    ring_mask = Image.new('L', (sw, sh), 0)
    rd = ImageDraw.Draw(ring_mask)
    rd.rounded_rectangle((inset, inset, sw - 1 - inset, sh - 1 - inset), max(0, sr - inset), outline=255, width=width)
    grad = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    step = max(2, sh // 18)
    for y in range(0, sh, step):
        c = _blend(top_col, bot_col, (y / max(1, sh - 1)) ** 0.85)
        gd.rectangle((0, y, sw, min(sh, y + step)), fill=c)
    border_img = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    border_img.paste(grad, (0, 0), ring_mask)
    im.alpha_composite(border_img)


def make_surface(
    w: int,
    h: int,
    radius: int,
    fill: str | tuple | None,
    outline: str | tuple | None = None,
    fill_bottom: str | tuple | None = None,
    glint: str | tuple | None = None,
    stroke: int = 1,
    oversample: int = 2,
    outline_bottom: str | tuple | None = None,
    glow: tuple[int, int, int, int] | None = None,
    depth_lip: int = 0,
    shadow_rgba: tuple[int, int, int, int] | None = None,
) -> Image.Image:
    """Cult UI 柔和同心圆角卡片/按钮/胶囊底图。"""
    w, h = max(2, w), max(2, h)
    s = 2 if oversample >= 2 else 1
    sw, sh = w * s, h * s
    sr = max(0, min(radius * s, min(sw, sh) // 2))
    im = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    lip = depth_lip * s
    body_h = max(4, sh - lip)
    body_r = min(sr, body_h // 2)
    if lip > 0:
        d.rounded_rectangle((0, lip, sw - 1, sh - 1), body_r, fill=shadow_rgba or (24, 24, 27, 26))

    top_c = _rgba(fill)
    bot_c = _rgba(fill_bottom) if fill_bottom else top_c
    if top_c:
        if bot_c == top_c:
            d.rounded_rectangle((0, 0, sw - 1, body_h - 1), body_r, fill=top_c)
        else:
            grad = Image.new('RGBA', (sw, body_h), (0, 0, 0, 0))
            gd = ImageDraw.Draw(grad)
            step = max(2, body_h // 20)
            for y in range(0, body_h, step):
                c = _blend(top_c, bot_c, y / max(1, body_h - 1))
                gd.rectangle((0, y, sw, min(body_h, y + step)), fill=c)
            mask = Image.new('L', (sw, body_h), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw - 1, body_h - 1), body_r, fill=255)
            im.paste(grad, (0, 0), mask)

    if glint and top_c and sw > body_r * 2 + 8:
        gc = _over(top_c, _rgba(glint))
        ins = max(1, stroke * s)
        d.line((body_r + 2, ins, sw - body_r - 3, ins), fill=gc, width=max(1, s))

    if outline:
        oc = _rgba(outline)
        sw_px = max(1, stroke * s)
        if outline_bottom:
            ob = _rgba(outline_bottom)
            target = im if lip == 0 else im.crop((0, 0, sw, body_h))
            _draw_grad_border(target, body_r, oc, ob, sw_px)
            if lip > 0:
                im.paste(target, (0, 0))
        elif oc[3] < 255 and top_c:
            ring = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
            ImageDraw.Draw(ring).rounded_rectangle((0, 0, sw - 1, body_h - 1), body_r, outline=oc, width=sw_px)
            im.alpha_composite(ring)
        else:
            d.rounded_rectangle((0, 0, sw - 1, body_h - 1), body_r, outline=oc, width=sw_px)

    return im.resize((w, h), Image.Resampling.LANCZOS) if s > 1 else im


@lru_cache(maxsize=192)
def render_surface(
    w: int,
    h: int,
    radius: int,
    fill: str | tuple | None,
    outline: str | tuple | None = None,
    fill_bottom: str | tuple | None = None,
    glint: str | tuple | None = None,
    stroke: int = 1,
    outline_bottom: str | tuple | None = None,
    glow: tuple[int, int, int, int] | None = None,
    depth_lip: int = 0,
    shadow_rgba: tuple[int, int, int, int] | None = None,
) -> Image.Image:
    # 纵向渐变在中间各列完全相同。保留圆角和滤波余量，只对窄样本超采样。
    edge = radius + stroke + 6
    sample_w = min(w, edge * 2 + 2)
    sample = make_surface(
        sample_w, h, radius, fill, outline, fill_bottom, glint, stroke,
        oversample=2, outline_bottom=outline_bottom, glow=glow, depth_lip=depth_lip, shadow_rgba=shadow_rgba,
    )
    if sample_w == w:
        return sample
    center = sample.crop((edge, 0, edge + 1, h))
    out = center.resize((w, h), Image.Resampling.NEAREST)
    out.paste(sample.crop((0, 0, edge, h)), (0, 0))
    out.paste(sample.crop((sample_w - edge, 0, sample_w, h)), (w - edge, 0))
    return out


@lru_cache(maxsize=24)
def render_header_bar(w: int, h: int, mode: str = 'dark') -> Image.Image:
    """Cult UI 极简柔和顶栏底板。"""
    p = palette(mode)
    w, h = max(4, w), max(4, h)
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    top_c = _rgba(p['header_top'])
    bot_c = _rgba(p['header_bot'])
    for y in range(h):
        d.line((0, y, w, y), fill=_blend(top_c, bot_c, y / max(1, h - 1)))
    d.line((0, h - 1, w, h - 1), fill=_rgba(p['header_line']))
    return im


@lru_cache(maxsize=32)
def render_window_rim(
    w: int,
    h: int,
    radius: int,
    mode: str = 'dark',
    key_hex: str = '#010203',
) -> Image.Image:
    """顶层圆角遮罩与渐隐外描边：外角填透明键色裁切过渡动效，内部全透明并叠加柔和 1px 外框。"""
    p = palette(mode)
    w, h = max(4, w), max(4, h)
    s = 2
    sw, sh = w * s, h * s
    sr = max(0, min(radius * s, min(sw, sh) // 2))

    # 1. 内圆角精确描边与顶部微高光（透明底）
    rim_hi = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    glint = p.get('shell_glint')
    if glint and sw > sr * 2 + 8:
        ImageDraw.Draw(rim_hi).line((sr + 2, s, sw - sr - 3, s), fill=_rgba(glint), width=s)
    _draw_grad_border(rim_hi, sr, _rgba(p['shell_out']), _rgba(p['shell_out_bot']), s)
    rim = rim_hi.resize((w, h), Image.Resampling.LANCZOS)

    # 2. 外角用透明键色实心填充，裁掉切页滑入/遮罩在圆角外露出的边角
    mask_hi = Image.new('L', (sw, sh), 0)
    ImageDraw.Draw(mask_hi).rounded_rectangle((0, 0, sw - 1, sh - 1), sr, fill=255)
    mask = mask_hi.resize((w, h), Image.Resampling.LANCZOS)
    outside = mask.point(lambda a: 255 if a < 120 else 0)
    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    out.paste(rim, (0, 0), mask.point(lambda a: 255 if a >= 120 else 0))
    out.paste(_rgba(key_hex), (0, 0), outside)
    return out


@lru_cache(maxsize=32)
def render_divider(w: int, h: int = 5, mode: str = 'dark') -> Image.Image:
    """极淡雅发丝分割线（两端渐隐，零花哨装饰）。"""
    p = palette(mode)
    s = 2
    sw, sh = max(20, w) * s, max(3, h) * s
    im = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cy = sh // 2
    cx = sw // 2
    rgb = p['div_line']
    peak = 24 if mode == 'light' else 28
    for x in range(0, sw, 2):
        edge_t = 1.0 - min(1.0, abs(x - cx) / max(1, sw / 2))
        a = round(peak * (edge_t ** 0.55))
        if a > 1:
            d.rectangle((x, cy - 1, x + 1, cy), fill=(*rgb, a))
    return im.resize((max(20, w), max(3, h)), Image.Resampling.LANCZOS)


@lru_cache(maxsize=96)
def render_glyph(kind: str, size: int, color: str) -> Image.Image:
    """4x 超采样极简现代单线图标（Family Drawer 风格轻盈点缀）。"""
    s = 4
    n = max(12, size) * s
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    p = lambda v: round(v * n / 24)
    c = _rgba(color)
    soft = (*c[:3], 36)
    dim_c = (*c[:3], 150)
    w = max(2, p(1.65))

    if kind == 'display':
        d.rounded_rectangle((p(2), p(4), p(22), p(18)), p(3), fill=soft, outline=c, width=w)
        d.rounded_rectangle((p(7), p(7), p(17), p(10)), p(1.5), fill=c)
        d.line((p(8), p(21), p(16), p(21)), fill=dim_c, width=w)
    elif kind == 'map':
        pts = [(p(3.5), p(6.5)), (p(9), p(4.6)), (p(15), p(6.8)), (p(20.5), p(4.9)),
               (p(20.5), p(17.4)), (p(15), p(19.3)), (p(9), p(17.1)), (p(3.5), p(19.0))]
        d.polygon(pts, fill=soft)
        d.line(pts + [pts[0]], fill=c, width=w, joint='curve')
        d.line((p(9), p(5.0), p(9), p(16.8)), fill=dim_c, width=max(1, p(1.3)))
        d.line((p(15), p(7.0), p(15), p(19.0)), fill=dim_c, width=max(1, p(1.3)))
        d.ellipse((p(10.8), p(9.7), p(13.2), p(12.1)), fill=c)
    elif kind == 'book':
        d.rounded_rectangle((p(4.6), p(3.8), p(19.4), p(20.2)), p(3.0), fill=soft, outline=c, width=w)
        d.line((p(8.4), p(4.2), p(8.4), p(19.8)), fill=dim_c, width=max(1, p(1.3)))
        d.line((p(11.0), p(8.8), p(16.4), p(8.8)), fill=c, width=max(1, p(1.5)))
        d.line((p(11.0), p(12.4), p(15.4), p(12.4)), fill=dim_c, width=max(1, p(1.4)))
        d.line((p(11.0), p(16.0), p(14.4), p(16.0)), fill=dim_c, width=max(1, p(1.4)))
    elif kind == 'pad':
        d.rounded_rectangle((p(3.2), p(6.4), p(20.8), p(17.6)), p(5.6), fill=soft, outline=c, width=w)
        d.line((p(7.0), p(12), p(11.0), p(12)), fill=c, width=max(2, p(1.6)))
        d.line((p(9.0), p(10), p(9.0), p(14)), fill=c, width=max(2, p(1.6)))
        d.ellipse((p(14.2), p(9.7), p(16.2), p(11.7)), fill=c)
        d.ellipse((p(16.4), p(12.1), p(18.4), p(14.1)), fill=dim_c)
    elif kind == 'gear':
        for y, dot_x in ((7.4, 9.4), (12.0, 15.0), (16.6, 10.8)):
            d.line((p(4.2), p(y), p(19.8), p(y)), fill=dim_c, width=max(1, p(1.5)))
            d.ellipse((p(dot_x - 2.1), p(y - 2.1), p(dot_x + 2.1), p(y + 2.1)), fill=c)
    elif kind == 'camera':
        for (x0, y0, x1, y1, x2, y2) in (
            (4.4, 8.6, 4.4, 4.4, 8.6, 4.4),
            (15.4, 4.4, 19.6, 4.4, 19.6, 8.6),
            (4.4, 15.4, 4.4, 19.6, 8.6, 19.6),
            (15.4, 19.6, 19.6, 19.6, 19.6, 15.4),
        ):
            d.line((p(x0), p(y0), p(x1), p(y1), p(x2), p(y2)), fill=c, width=w, joint='curve')
        d.ellipse((p(9.2), p(9.2), p(14.8), p(14.8)), outline=c, width=max(1, p(1.5)))
    elif kind == 'warn':
        pts = [(p(12), p(4.4)), (p(20.0), p(18.6)), (p(4.0), p(18.6))]
        d.polygon(pts, fill=soft)
        d.line(pts + [pts[0]], fill=c, width=w, joint='curve')
        d.line((p(12), p(9.4), p(12), p(13.8)), fill=c, width=max(2, p(1.6)))
        d.ellipse((p(11.1), p(15.4), p(12.9), p(17.2)), fill=c)

    return im.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=64)
def render_emblem(size: int, active: bool = False, mode: str = 'dark') -> Image.Image:
    """4x 超采样极简 Cult UI 风格圆形罗盘徽标（柔雾深灰香槟金 / 纯净浅色）。"""
    s = 4
    n = max(16, size) * s
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    p = lambda v: round(v * n / 40)

    light = mode == 'light'
    if active:
        bg_top = (24, 24, 27, 255) if light else (52, 46, 36, 255)
        bg_bot = (14, 14, 17, 255) if light else (36, 32, 26, 255)
        ring_c = (255, 255, 255, 130) if light else (235, 218, 184, 148)
        ptr_hi = (52, 211, 153, 255) if light else (239, 227, 204, 255)
        ptr_lo = (16, 185, 129, 255) if light else (210, 185, 138, 255)
        dot_c = (255, 255, 255, 255) if light else (30, 27, 22, 255)
        b_top = (44, 44, 52, 255) if light else (112, 98, 76, 255)
        b_bot = (18, 18, 22, 255) if light else (68, 59, 46, 255)
    else:
        bg_top = (244, 244, 248, 255) if light else (40, 42, 50, 255)
        bg_bot = (234, 234, 240, 255) if light else (29, 30, 37, 255)
        ring_c = (113, 113, 122, 115) if light else (207, 201, 190, 120)
        ptr_hi = (24, 24, 27, 255) if light else (217, 194, 152, 255)
        ptr_lo = (82, 82, 91, 255) if light else (164, 144, 110, 255)
        dot_c = (255, 255, 255, 255) if light else (28, 26, 23, 255)
        b_top = (224, 224, 232, 255) if light else (64, 66, 78, 255)
        b_bot = (212, 212, 222, 255) if light else (44, 46, 55, 255)

    grad = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(0, n, 4):
        gd.rectangle((0, y, n, min(n, y + 4)), fill=_blend(bg_top, bg_bot, y / max(1, n - 1)))
    mask = Image.new('L', (n, n), 0)
    ImageDraw.Draw(mask).rounded_rectangle((p(1), p(1), p(39), p(39)), p(13), fill=255)
    im.paste(grad, (0, 0), mask)
    _draw_grad_border(im, p(13), b_top, b_bot, max(2, p(1.1)), inset=p(1))

    cx, cy = n / 2, n / 2
    fx = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    fd.ellipse((cx - p(11.6), cy - p(11.6), cx + p(11.6), cy + p(11.6)), outline=ring_c, width=max(2, p(1.25)))
    for deg in (0, 90, 180, 270):
        rad = math.radians(deg)
        fd.line((cx + p(9.6) * math.cos(rad), cy + p(9.6) * math.sin(rad),
                 cx + p(12.2) * math.cos(rad), cy + p(12.2) * math.sin(rad)),
                fill=(*ring_c[:3], 180), width=max(2, p(1.1)))
    im.alpha_composite(fx)

    rad = math.radians(-45)
    tip = (cx + p(10.6) * math.cos(rad), cy + p(10.6) * math.sin(rad))
    tail = (cx - p(5.4) * math.cos(rad), cy - p(5.4) * math.sin(rad))
    perp = rad + math.pi / 2
    left = (cx + p(2.8) * math.cos(perp), cy + p(2.8) * math.sin(perp))
    right = (cx - p(2.8) * math.cos(perp), cy - p(2.8) * math.sin(perp))
    d.polygon([tip, left, tail], fill=ptr_hi)
    d.polygon([tip, right, tail], fill=ptr_lo)
    d.ellipse((cx - p(2.2), cy - p(2.2), cx + p(2.2), cy + p(2.2)), fill=dot_c)

    return im.resize((size, size), Image.Resampling.LANCZOS)


def round_image(
    im: Image.Image,
    radius: int,
    border: str | tuple | None = (24, 24, 27, 26),
    scrim_top: int = 0,
    scrim_bottom: int = 0,
    corners: bool = False,
) -> Image.Image:
    """纯净柔和的抗锯齿大圆角相框。"""
    src = im.convert('RGBA')
    w, h = src.size
    if scrim_top > 0:
        band_h = min(h, scrim_top)
        scrim = Image.new('RGBA', (w, band_h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(scrim)
        for y in range(band_h):
            t = 1.0 - y / max(1, band_h - 1)
            a = round(175 * (t ** 1.45))
            sd.line((0, y, w, y), fill=(12, 12, 15, a))
        src.alpha_composite(scrim, (0, 0))
    if scrim_bottom > 0:
        band_h = min(h, scrim_bottom)
        scrim = Image.new('RGBA', (w, band_h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(scrim)
        for y in range(band_h):
            t = y / max(1, band_h - 1)
            a = round(182 * (t ** 1.45))
            sd.line((0, y, w, y), fill=(12, 12, 15, a))
        src.alpha_composite(scrim, (0, h - band_h))

    s = 2
    mask = Image.new('L', (w * s, h * s), 0)
    r = max(0, min(radius * s, min(w, h) * s // 2))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * s - 1, h * s - 1), r, fill=255)
    mask = mask.resize((w, h), Image.Resampling.LANCZOS)
    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    out.paste(src, (0, 0), mask)

    if border:
        frame = Image.new('RGBA', (w * s, h * s), (0, 0, 0, 0))
        bc = _rgba(border)
        bot_bc = (bc[0], bc[1], bc[2], max(12, bc[3] // 2))
        _draw_grad_border(frame, r, bc, bot_bc, s)
        out.alpha_composite(frame.resize((w, h), Image.Resampling.LANCZOS))
    return out


class TkAssetCache:
    """绑定到单个 Radar 实例的 PhotoImage LRU 缓存，支持动态换肤清理。"""

    def __init__(self, limit: int = 220):
        self.limit = limit
        self._cache: OrderedDict[tuple, ImageTk.PhotoImage] = OrderedDict()
        self._frame_refs: list[ImageTk.PhotoImage] = []

    def clear(self):
        self._cache.clear()
        self._frame_refs.clear()

    def begin_frame(self):
        self._frame_refs.clear()

    def hold(self, photo: ImageTk.PhotoImage) -> ImageTk.PhotoImage:
        self._frame_refs.append(photo)
        return photo

    def _get(self, key: tuple, factory) -> ImageTk.PhotoImage:
        photo = self._cache.get(key)
        if photo is not None:
            self._cache.move_to_end(key)
            return photo
        photo = ImageTk.PhotoImage(factory())
        self._cache[key] = photo
        if len(self._cache) > self.limit:
            self._cache.popitem(last=False)
        return photo

    def surface(
        self,
        w: int,
        h: int,
        radius: int,
        fill: str | tuple | None,
        outline: str | tuple | None = None,
        fill_bottom: str | tuple | None = None,
        glint: str | tuple | None = None,
        stroke: int = 1,
        outline_bottom: str | tuple | None = None,
        glow: tuple[int, int, int, int] | None = None,
        depth_lip: int = 0,
        shadow_rgba: tuple[int, int, int, int] | None = None,
    ) -> ImageTk.PhotoImage:
        key = ('surf', w, h, radius, fill, outline, fill_bottom, glint, stroke, outline_bottom, glow, depth_lip, shadow_rgba)
        return self._get(key, lambda: render_surface(
            w, h, radius, fill, outline, fill_bottom, glint, stroke, outline_bottom, glow, depth_lip, shadow_rgba
        ))

    def emblem(self, size: int, active: bool = False, mode: str = 'dark') -> ImageTk.PhotoImage:
        key = ('emblem', size, active, mode)
        return self._get(key, lambda: render_emblem(size, active, mode))

    def header_bar(self, w: int, h: int, mode: str = 'dark') -> ImageTk.PhotoImage:
        key = ('hbar', w, h, mode)
        return self._get(key, lambda: render_header_bar(w, h, mode))

    def window_edges(self, w: int, h: int, radius: int, mode: str, key_hex: str):
        # 保留两侧圆角；上下直边只需拉伸中间一列，避免每帧合成整窗透明图。
        edge = radius + 6
        key = ('edges', w, h, radius, mode, key_hex)
        def strip(index):
            rim = render_window_rim(edge * 2 + 2, h, radius, mode, key_hex)
            if index < 2:
                x = 0 if index == 0 else edge + 2
                return rim.crop((x, 0, x + edge, h))
            y = 0 if index == 2 else h - 5
            line = rim.crop((edge, y, edge + 1, y + 5))
            return line.resize((w - 2 * edge, 5), Image.Resampling.NEAREST)

        for i, (x, y) in enumerate(((0, 0), (w - edge, 0), (edge, 0), (edge, h - 5))):
            yield x, y, self._get((*key, i), lambda: strip(i))

    def slide_edge(self, w: int, radius: int, mode: str, key_hex: str) -> ImageTk.PhotoImage:
        def build():
            h = radius * 2 + 2
            rim = render_window_rim(w, h, radius, mode, key_hex)
            return rim.crop((0, h - radius, w, h))
        return self._get(('slide_edge', w, radius, mode, key_hex), build)

    def shell(self, w: int, h: int, radius: int, mode: str, live: bool) -> ImageTk.PhotoImage:
        def build():
            p = palette(mode)
            outline = p['shell_out_live'] if live else p['shell_out']
            im = render_surface(w, h, radius, p['shell_top'], outline, p['shell_bot'],
                                p['shell_glint'], outline_bottom=p['shell_out_bot']).copy()
            im.putalpha(im.getchannel('A').point(lambda a: 255 if a >= 120 else 0))
            return im
        return self._get(('shell', w, h, radius, mode, live), build)

    def divider(self, w: int, h: int = 5, mode: str = 'dark') -> ImageTk.PhotoImage:
        key = ('div', w, h, mode)
        return self._get(key, lambda: render_divider(w, h, mode))

    def glyph(self, kind: str, size: int, color: str) -> ImageTk.PhotoImage:
        key = ('glyph', kind, size, color)
        return self._get(key, lambda: render_glyph(kind, size, color))
