"""零依赖本地微后端：通过 127.0.0.1 + 一次性安全 Token 驱动一体化 Apple 毛玻璃主窗口。"""
from __future__ import annotations

import ctypes
import io
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from functools import lru_cache
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image

from atlas_data import INFO, picture_ids, picture_path
from capture import hdr_enabled
from desk import GROUPS, PRESETS
from diagnostics import export_diagnosis
from explore import CHESTS, MATERIALS
from extras import APP_VERSION, check_update
from gamepad import ACTIONS, KEYBOARD, MODES, describe, key_name
from hotkeys import debug_key_available
from locator import BASE, DATA_DIR, LIBRARY, Fix
from navigation import distance
from observations import HAS_VISION as HAS_TEMPLATES
from quests import KINDS, PHASES, QUESTS, position, zones

UI_DIR = Path(__file__).resolve().parent / 'ui'
UI_FILE = UI_DIR / 'index.html'
PHOTO_KEY_RE = re.compile(r'^[A-Za-z0-9_-]{1,32}$')
_HDR_CACHE: tuple[float, bool | None] = (0.0, None)
_BACKUP_CACHE: tuple[float, Path | None, int] = (0.0, None, 0)


def _cached_backups(backup_dir: Path) -> int:
    global _BACKUP_CACHE
    now = time.monotonic()
    if _BACKUP_CACHE[1] == backup_dir and now - _BACKUP_CACHE[0] < 5.0:
        return _BACKUP_CACHE[2]
    count = len(list(backup_dir.glob('progress_*.json'))) if backup_dir.is_dir() else 0
    _BACKUP_CACHE = (now, backup_dir, count)
    return count


def _cached_hdr() -> bool | None:
    global _HDR_CACHE
    now = time.monotonic()
    if now - _HDR_CACHE[0] >= 60.0 or _HDR_CACHE[0] == 0.0:
        _HDR_CACHE = (now, hdr_enabled())
    return _HDR_CACHE[1]
EDGE_PATHS = (
    Path(os.environ.get('ProgramFiles(x86)', '')) / 'Microsoft' / 'Edge' / 'Application' / 'msedge.exe',
    Path(os.environ.get('ProgramFiles', '')) / 'Microsoft' / 'Edge' / 'Application' / 'msedge.exe',
    Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft' / 'Edge' / 'Application' / 'msedge.exe',
)


def find_edge() -> str | None:
    for path in EDGE_PATHS:
        if path.is_file():
            return str(path)
    return shutil.which('msedge')


def _spot_name(r, num: int) -> str:
    spot = r.plan.spots.get(num)
    if not spot:
        return f'点位 {num}'
    area = r.areas[spot.area] if 0 <= spot.area < len(r.areas) else ''
    return f'{spot.name} · {area}' if area else spot.name


@lru_cache(maxsize=1)
def _map_jpeg_bytes(base: Path) -> bytes:
    jpg = base / 'streets.jpg'
    if jpg.is_file():
        return jpg.read_bytes()
    # Library 只带 PNG。由请求线程独立转码，避免占用处理热键和定位的主线程。
    buf = io.BytesIO()
    with Image.open(base / 'city.png') as image:
        image.convert('RGB').save(buf, format='JPEG', quality=86)
    return buf.getvalue()


@lru_cache(maxsize=1)
def _map_size(base: Path) -> tuple[int, int]:
    with Image.open(base / 'city.png') as image:
        return image.size


def build_map_data(r, underground: bool = False) -> dict:
    done_set = set(r.done)
    inf_set = set(r.inferred)
    respawn_set = r.respawns.hidden_ids()
    selected = r.plan.selected
    merged = r.plan.merged_mechanisms(r.chests_visible)
    photos = picture_ids()
    width, height = _map_size(BASE)
    points = []
    for sid, sp in r.plan.spots.items():
        if sid in merged or bool(sp.underground) != bool(underground):
            continue
        if sp.category not in selected and sid != r.plan.pinned:
            continue
        code_id = INFO.get(sid, {}).get('id', '')
        points.append({
            'id': sid,
            'x': round(sp.x, 1),
            'y': round(sp.y, 1),
            'cat': sp.category,
            'name': sp.name,
            'area': r.areas[sp.area] if 0 <= sp.area < len(r.areas) else '',
            'color': sp.color,
            'done': sid in done_set,
            'inferred': sid in inf_set,
            'cooldown': sid in respawn_set,
            'is_material': sp.category in MATERIALS,
            'pinned': sid == r.plan.pinned,
            'code': sp.code,
            'tip': sp.tip or INFO.get(sid, {}).get('hint', ''),
            'code_id': code_id,
            'has_photo': bool(code_id and code_id.casefold() in photos),
        })
    route_pts = []
    for nid in r.plan.route[:16]:
        sp = r.plan.spots.get(nid)
        if sp and nid not in merged and bool(sp.underground) == bool(underground):
            route_pts.append([round(sp.x, 1), round(sp.y, 1)])
    # 机关 <-> 精工箱配对连线（仅显示两端至少有一端未收集的同层连线）
    pair_links = []
    for mech_id, box_id in r.plan.rewards.items():
        if mech_id in done_set and box_id in done_set:
            continue
        ma, mb = r.plan.spots.get(mech_id), r.plan.spots.get(box_id)
        if not ma or not mb or bool(ma.underground) != bool(underground) or bool(mb.underground) != bool(underground):
            continue
        if ma.category not in selected and mb.category not in selected and r.plan.pinned not in (mech_id, box_id):
            continue
        pair_links.append([round(ma.x, 1), round(ma.y, 1), round(mb.x, 1), round(mb.y, 1)])
    # 当前钉选或实时追踪的任务查找范围多边形
    quest_zones = []
    if not underground:
        q_ids = []
        for qid in (r.plan.pinned, r.tracker.current):
            if qid in QUESTS and qid not in q_ids:
                q_ids.append(qid)
        for qid in q_ids:
            poly = zones(qid, r.book.log.step(qid))
            if poly:
                quest_zones.append({
                    'id': qid,
                    'title': QUESTS[qid]['title'],
                    'points': [[round(px, 1), round(py, 1)] for px, py in poly],
                })
    fix_info = None
    if r.fix:
        fix_info = {'x': r.fix.x, 'y': r.fix.y, 'angle': r.fix.angle, 'status': r.status}
    return {
        'width': width,
        'height': height,
        'underground': bool(underground),
        'fix': fix_info,
        'route': route_pts,
        'pair_links': pair_links,
        'quest_zones': quest_zones,
        'points': points,
    }


def build_quests_data(r) -> dict:
    done_set = set(r.done)
    log = r.book.log
    items = []
    for num, q in QUESTS.items():
        step = log.step(num)
        x, y = position(num, step)
        items.append({
            'id': num,
            'code_id': q['id'],
            'title': q['title'],
            'kind': q['kind'],
            'area_idx': q['area'],
            'area': r.areas[q['area']] if 0 <= q['area'] < len(r.areas) else '',
            'role': q.get('role', ''),
            'clue': q.get('clue', ''),
            'steps': q.get('steps', []),
            'step': step,
            'done': num in done_set,
            'status': log.status(num, done_set),
            'missing': log.missing(num, done_set),
            'pinned': r.plan.pinned == num,
            'x': round(x * 2),
            'y': round(y * 2),
        })
    order = {'可尝试': 0, '待核对': 1, '查范围': 2, '缺前置': 3, '已完成': 4}
    items.sort(key=lambda it: (order.get(it['status'], 9), it['area_idx'], it['code_id']))
    return {
        'phases': list(PHASES),
        'phase': log.phase,
        'rep': log.rep,
        'areas': list(r.areas),
        'kinds': list(KINDS),
        'items': items,
    }


def build_state(r) -> dict:
    available_groups = {
        g: [item for item in items if item in r.plan.categories]
        for g, items in GROUPS.items()
    }
    available_groups = {g: items for g, items in available_groups.items() if items}
    presets = {
        label: {'group': grp, 'items': [i for i in items if i in r.plan.categories]}
        for label, grp, items in PRESETS
    }
    backups = _cached_backups(r.backup_dir)
    target = None
    if r.boxes:
        dist, num, *_ = r.boxes[0]
        spot = r.plan.spots[num]
        area = r.areas[spot.area] if 0 <= spot.area < len(r.areas) else ''
        target = {
            'id': num,
            'code_id': INFO.get(num, {}).get('id', str(num)),
            'name': spot.name,
            'area': area,
            'distance': distance(dist),
            'x': int(spot.x * 2),
            'y': int(spot.y * 2),
            'tip': spot.code or spot.tip or '',
        }

    respawn_entries = r.respawns.entries(r.plan.spots)
    if not respawn_entries:
        for sid, spot in r.plan.spots.items():
            if spot.category in MATERIALS:
                respawn_entries.append({
                    'id': sid,
                    'category': spot.category,
                    'name': _spot_name(r, sid),
                    'color': spot.color,
                    'remaining': 0,
                    'ttl': 86400,
                })
                if len(respawn_entries) >= 3:
                    break

    auto_rows = [
        {
            'num': row[0],
            'id': INFO.get(row[0], {}).get('id', str(row[0])),
            'name': _spot_name(r, row[0]),
            'tag': row[1],
            'time': row[2],
        }
        for row in reversed(r.history[-40:])
        if row[0] in r.done
    ]
    inferred_rows = [
        {
            'num': num,
            'id': INFO.get(num, {}).get('id', str(num)),
            'name': _spot_name(r, num),
            'tag': '疑似已开',
            'time': next((row[2] for row in reversed(r.history) if row[0] == num), '本机推测'),
        }
        for num in reversed(r.inferred[-40:])
    ]
    deferred_rows = [
        {
            'num': num,
            'id': INFO.get(num, {}).get('id', str(num)),
            'name': _spot_name(r, num),
            'tag': '路过延后',
            'time': '本轮待复核',
        }
        for num in sorted(r.deferred)[:40]
    ]

    kb = r.pad.bindings.get('键盘', {})
    ms = r.pad.bindings.get('鼠标', {})

    def _km_label(action: str) -> str:
        parts = [key_name(t.get(action, 0)) for t in (kb, ms) if t.get(action, 0)]
        return ' / '.join(parts) if parts else '未绑定'

    km_rows = [{'label': ACTIONS[a], 'key': _km_label(a)} for a in ('menu', 'map', 'skip', 'detail', 'mark', 'undo')]
    km_rows.sort(key=lambda row: row['key'] == '未绑定')
    pad_rows = [{'label': ACTIONS[a], 'key': describe(r.pad.keys.get(a, 0))} for a in ('map', 'detail', 'mark', 'menu', 'skip', 'undo')]
    pad_rows.sort(key=lambda row: row['key'] == '未绑定')

    bindings_detail = [
        {
            'action': act,
            'label': label,
            'keyboard': key_name(kb.get(act, 0)),
            'mouse': key_name(ms.get(act, 0)),
            'gamepad': describe(r.pad.keys.get(act, 0)),
        }
        for act, label in ACTIONS.items()
    ]

    reader = r.reader
    ocr_stats = getattr(reader, 'stats', None) or {}
    return {
        'version': APP_VERSION,
        'live': bool(r.live),
        'has_game': bool(r.play.target or r.play.hwnd),
        'status': r.status,
        'theme': r.pad.theme,
        'guide_done': bool(r.pad.guide_done),
        'display_mode': r.pad.mode,
        'motion_predict': bool(r.pad.motion_predict),
        'route_enabled': bool(r.plan.enabled),
        'prefer_precious': bool(r.plan.prefer),
        'region_enabled': bool(r.pad.region),
        'chests_enabled': bool(r.pad.chests),
        'gamepad_enabled': bool(r.pad.enabled),
        'hud_lock': bool(r.pad.hud_lock),
        'hud_scale': round(float(r.pad.hud_scale), 2),
        'hud_alpha': round(float(r.pad.hud_alpha), 2),
        'island_position': 'default' if r.pad.position is None else 'left' if r.pad.position == 'left' else 'custom',
        'ocr_preferred': r.pad.ocr,
        'ocr_engine': getattr(reader, 'engine', '') or r.last_engine or r.pad.ocr,
        'ocr_stats': ocr_stats,
        'debug_capture': r.debug_capture is not None,
        'debug_key': r.debug_capture is not None and debug_key_available(r.pad),
        'debug_status': r.debug_capture.status if r.debug_capture is not None else '',
        'hdr': _cached_hdr(),
        'has_templates': HAS_TEMPLATES,
        'map_source': 'Gucia Library 导入版' if BASE == LIBRARY else '本机整合版',
        'total_spots': len(r.plan.spots),
        'total_chests': len(r.plan.chests),
        'done_count': len(r.done),
        'inferred_count': len(r.inferred),
        'deferred_count': len(r.deferred),
        'backups_count': backups,
        'underground': bool(r.under),
        'screenshot_fix': [r.fix.x, r.fix.y, r.fix.angle] if r.status == '截图定位' and r.fix else None,
        'target': target,
        'groups': available_groups,
        'presets': presets,
        'selected': [k for k in r.plan.categories if k in r.plan.selected],
        'respawns': respawn_entries,
        'profiles': r.profiles.list_profiles(),
        'active_profile': r.profiles.active,
        'records': {'自动': auto_rows, '疑似': inferred_rows, '延后': deferred_rows},
        'shortcuts': {'键鼠': km_rows, '手柄': pad_rows},
        'bindings_detail': bindings_detail,
    }


def perform_action(r, action: str, payload: dict) -> dict:
    if action == 'toggle_live':
        if r.live:
            r.ui.stop()
            r.render()
            return {'message': '已停止实时识别'}
        r.start_live()
        r.render()
        return {'message': '已开启实时识别，切回游戏露出小地图即可显示灵动岛'}

    if action == 'set_theme':
        mode = 'light' if payload.get('theme') == 'light' else 'dark'
        r.set_theme(mode)
        r.render()
        return {'message': f'已切换为{"浅色" if mode == "light" else "深色"}磨砂主题'}

    if action == 'set_filters':
        items = payload.get('selected') or []
        valid = {str(k) for k in items if k in r.plan.categories}
        if not valid:
            raise ValueError('请至少保留一类目标')
        r.plan.selected = valid
        r.save_filters()
        r.plan.route.clear()
        r.last_drawn = None
        r.render()
        return {'message': f'已保存 {len(valid)} 类目标筛选'}

    if action == 'apply_preset':
        name = str(payload.get('preset', ''))
        match = next((items for label, _, items in PRESETS if label == name), None)
        if not match:
            raise ValueError('未知筛选预设')
        valid = {k for k in match if k in r.plan.categories}
        r.plan.selected = valid
        r.save_filters()
        r.plan.route.clear()
        r.last_drawn = None
        r.render()
        return {'message': f'已切换「{name}」预设（{len(valid)} 类）'}

    if action == 'export_share':
        return {'code': r.export_share_code(), 'message': '已生成路线分享码'}

    if action == 'import_share':
        parsed = r.import_share_code(str(payload.get('code', '')))
        r.render()
        return {'message': f'已导入 {len(parsed["selected"])} 类筛选目标'}

    if action == 'mark_respawn':
        sid = int(payload['id'])
        ttl = payload.get('ttl')
        r.mark_respawn(sid, ttl=int(ttl) if ttl is not None else None)
        r.render()
        return {'message': '已记录采集时间，到期自动恢复'}

    if action == 'reset_respawn':
        sid = int(payload['id'])
        r.reset_respawn(sid)
        r.render()
        return {'message': '已手动恢复该采集点'}

    if action == 'switch_profile':
        active = r.switch_profile(str(payload.get('name', '')))
        r.render()
        return {'message': f'已切换至存档「{active}」'}

    if action == 'create_profile':
        active = r.create_profile(str(payload.get('name', '')), str(payload.get('note', '')))
        r.render()
        return {'message': f'已新建并切换至存档「{active}」'}

    if action == 'restore_item':
        num = int(payload['num'])
        kind = str(payload.get('kind', '自动'))
        if kind == '延后':
            r.release_deferred({num}, '面板恢复')
        else:
            r.restore(num)
        r.render()
        return {'message': '已恢复显示该点位'}

    if action == 'clear_deferred':
        r.clear_deferred()
        r.render()
        return {'message': '已清空路过延后队列'}

    if action == 'set_display_mode':
        mode = str(payload.get('mode', '精简'))
        if mode not in MODES:
            raise ValueError('不支持的显示形态')
        r.ui.pad_option('mode', mode)
        r.render()
        return {'message': f'游戏内显示已切换为「{"灵动岛" if mode == "精简" else mode}」'}

    if action == 'set_motion_predict':
        enabled = bool(payload.get('enabled', True))
        r.set_motion_predict(enabled)
        return {'message': f'2D 速度预测防抖已{"开启" if enabled else "关闭"}'}

    if action == 'set_route_enabled':
        r.plan.enabled = bool(payload.get('enabled', True))
        r.plan.route.clear()
        r.last_drawn = None
        r.render()
        return {'message': '已切换为沿街路线规划' if r.plan.enabled else '已切换为直线就近指引'}

    if action == 'set_prefer_precious':
        r.plan.prefer = bool(payload.get('enabled', False))
        r.plan.route.clear()
        r.last_drawn = None
        r.render()
        return {'message': '已优先指引珍藏宝箱' if r.plan.prefer else '已恢复按距离均衡指引'}

    if action == 'toggle_region':
        want = payload.get('enabled')
        if want is None or bool(want) != bool(r.pad.region):
            r.toggle_option('region')
            r.render()
        return {'message': f'跨街区区域播报已{"开启" if r.pad.region else "关闭"}'}

    if action == 'toggle_chests':
        want = payload.get('enabled')
        if want is None or bool(want) != bool(r.pad.chests):
            r.toggle_option('chests')
            r.render()
        return {'message': f'宝箱自动探查与消点已{"开启" if r.pad.chests else "关闭"}'}

    if action == 'toggle_gamepad':
        want = payload.get('enabled')
        if want is None or bool(want) != bool(r.pad.enabled):
            r.pad.enabled = not r.pad.enabled
            r.pad.save()
            r.last_drawn = None
            r.render()
        return {'message': f'游戏手柄控制已{"开启" if r.pad.enabled else "关闭"}'}

    if action == 'set_island_position':
        pos = str(payload.get('position', 'default'))
        r.pad.position = 'left' if pos == 'left' else None
        r.pad.save()
        r.last_drawn = None
        if r.live and r.play.hwnd:
            r.guide.present()
        return {'message': '灵动岛已停靠至小地图左侧竖栏' if pos == 'left' else '灵动岛已重置至默认推荐位（小地图右侧）'}

    if action == 'set_hud_lock':
        enabled = bool(payload.get('enabled', False))
        r.pad.hud_lock = enabled
        r.pad.save()
        if r.live and r.play.hwnd and r.guide.bounds:
            r.guide.present()
        return {'message': '灵动岛已锁定并开启鼠标穿透（游戏内零误触）' if enabled else '已解除锁定，游戏内可直接拖动灵动岛'}

    if action == 'set_hud_scale':
        val = round(max(0.8, min(1.3, float(payload.get('scale', 1.0)))), 2)
        r.pad.hud_scale = val
        r.pad.save()
        r.last_drawn = None
        if r.live and r.play.hwnd:
            r.update_guide()
        return {'message': f'灵动岛缩放已设为 {round(val * 100)}%'}

    if action == 'set_hud_alpha':
        val = round(max(0.55, min(1.0, float(payload.get('alpha', 1.0)))), 2)
        r.pad.hud_alpha = val
        r.pad.save()
        if r.live and r.play.hwnd and r.guide.bounds:
            r.guide.present()
        return {'message': f'灵动岛透明度已设为 {round(val * 100)}%'}

    if action == 'preview_island':
        r.guide.preview_desktop(3.2)
        return {'message': '已在桌面弹出 3 秒真灵动岛预览（按当前位置、缩放与透明度展示）'}

    if action == 'set_debug_capture':
        r.set_debug_capture(payload.get('enabled') is True)
        return {'message': '已开启本次采集' if r.debug_capture is not None else '已关闭采集并清空缓存'}

    if action == 'save_debug_capture':
        return {'message': r.save_debug_capture('按钮')}

    if action == 'set_ocr':
        eng = 'ONNX' if payload.get('engine') == 'ONNX' else 'Windows'
        if r.pad.ocr != eng:
            r.pad.ocr = eng
            r.pad.save()
            r.stop_reader()
            r.last_drawn = None
            r.render()
        return {'message': f'文字识别已设为 {eng} 优先'}

    if action == 'bind_key':
        kind = str(payload.get('kind', '键盘'))
        act = str(payload.get('action', ''))
        code = int(payload.get('code', 0))
        if kind not in ('键盘', '鼠标') or act not in ACTIONS:
            raise ValueError('无效键位目标')
        r.pad.bind_key(kind, act, code)
        r.last_drawn = None
        return {'message': r.pad.message or '键位已更新'}

    if action == 'reset_keys':
        r.pad.bindings['键盘'].update(KEYBOARD)
        r.pad.bindings['鼠标'] = dict.fromkeys(ACTIONS, 0)
        r.pad.save()
        r.last_drawn = None
        return {'message': '已恢复默认键鼠快捷键'}

    if action == 'set_origin':
        x, y = round(float(payload['x'])), round(float(payload['y']))
        r.manual(Fix(x, y, 0, 1.0))
        r.render()
        return {'message': f'已设置离线起点（{x * 2}, {y * 2}）并重新规划路线'}

    if action == 'choose_spot':
        num = int(payload['id'])
        if num not in r.plan.spots:
            raise ValueError('未知点位')
        r.under = bool(r.plan.spots[num].underground)
        r.choose(num)
        r.render()
        return {'message': f'已设为当前指引目标：{r.plan.spots[num].name}'}

    if action in ('toggle_spot_done', 'quest_mark'):
        num = int(payload['id'])
        quest = action == 'quest_mark'
        if quest and num not in QUESTS:
            raise ValueError('未知任务')
        if num not in r.plan.spots:
            raise ValueError('未知点位')
        # 旧界面只发编号。新界面发送按钮上写的操作，连点或自动记账后再点不会反向撤销。
        if payload.get('done') == (num in r.done):
            return {}
        if num in r.done:
            r.restore(num)
            msg = '已恢复任务为未完成' if quest else '已撤销收集记录'
        else:
            r.confirm(num, '任务簿手动' if quest else '地图手动')
            msg = '已标记任务完成' if quest else '已标记为已收集'
        r.render()
        return {'message': msg}

    if action == 'toggle_layer':
        r.under = bool(payload.get('underground', False))
        r.plan.route.clear()
        r.last_drawn = None
        r.render()
        return {'message': '已切换至地下层' if r.under else '已切换至地表层'}

    if action == 'screenshot_locate':
        r.root.after(0, lambda: (r.from_image(), r.render()))
        return {'message': '已弹出截图选择窗口，选完后自动定位', 'pending': True}

    if action == 'quest_step':
        num = int(payload['id'])
        step = int(payload['step'])
        if num not in QUESTS:
            raise ValueError('未知任务')
        q = QUESTS[num]
        r.book.log.steps[q['id']] = max(0, min(step, max(0, len(q.get('steps', [])) - 1)))
        r.book.log.save()
        r.book.move_marker(num)
        r.render()
        return {'message': f'已更新任务进度至第 {step + 1} 步'}

    if action == 'quest_progress':
        if 'phase' in payload:
            r.book.log.phase = int(payload['phase'])
        if 'rep' in payload:
            r.book.log.rep = int(payload['rep'])
        r.book.log.save()
        r.render()
        return {'message': '已保存主线与声望进度'}

    if action == 'import_progress':
        r.root.after(0, lambda: (r.transfer(True), r.render()))
        return {'message': '已弹出文件选择窗口，导入完成后自动刷新进度', 'pending': True}

    if action == 'export_progress':
        r.root.after(0, lambda: (r.transfer(False), r.render()))
        return {'message': '已弹出导出保存窗口', 'pending': True}

    if action == 'update_map':
        r.root.after(0, r.update_map)
        return {'message': '已打开地图包更新向导', 'pending': True}

    if action == 'export_diagnosis':
        text = r.build_diagnosis_text()
        out = r.filter_path.with_name('diagnosis_summary.txt')
        export_diagnosis(out, text)
        return {'message': f'已导出脱敏诊断摘要至 {out.name}', 'text': text}

    if action == 'finish_guide':
        r.pad.guide_done = True
        r.pad.save()
        return {'message': '新手指引已完成，左下角随时可重看'}

    if action == 'return_game':
        target = r.play.target or r.play.hwnd
        if target:
            r.play.resume()
            return {'message': '已切回游戏窗口'}
        raise ValueError('当前未检测到可返回的游戏窗口，请先切进游戏')

    if action == 'open_data':
        r.open_data()
        return {'message': '已打开数据目录'}

    if action == 'open_url':
        url = str(payload.get('url', ''))
        if url.startswith(('https://github.com/', 'https://ghfast.top/')):
            webbrowser.open(url)
            return {'message': '已在浏览器中打开发布页'}
        raise ValueError('仅允许打开官方发布页或镜像页')

    raise ValueError(f'未知操作：{action}')


class WebPanel:
    """仅监听 127.0.0.1 的本地前端桥接服务（支持单窗口关窗自动退出）。"""

    def __init__(self, radar, direct: bool = False, auto_exit: bool = False):
        self.radar = radar
        self.direct = direct
        self.auto_exit = auto_exit
        self.token = secrets.token_urlsafe(18)
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port = 0
        self._queue: queue.Queue = queue.Queue()
        self._drain_job = None
        self._exit_job = None
        self._last_seen = 0.0
        self._hwnd = 0
        self._hwnd_checked = 0.0
        self._stopping = False

    def _drain(self) -> None:
        self._drain_job = None
        while True:
            try:
                fn, done, box = self._queue.get_nowait()
            except queue.Empty:
                break
            if self._stopping:
                box['error'] = RuntimeError('服务正在关闭')
                done.set()
                continue
            try:
                box['result'] = fn()
            except Exception as exc:
                box['error'] = exc
            finally:
                done.set()
        if not self._stopping and self.server is not None and self.radar.root.winfo_exists():
            gap = 45 if self.radar.guide.job is not None else 15
            self._drain_job = self.radar.root.after(gap, self._drain)

    def _schedule_exit_check(self) -> None:
        if not self.auto_exit or self.server is None:
            return
        mark = time.monotonic()
        self._last_seen = mark

        def _check():
            self._exit_job = None
            if self._last_seen == mark and not self.radar.closing and self.radar.root.winfo_exists():
                self.radar.closing = True
                self.radar.root.destroy()

        if self._exit_job is not None:
            try:
                self.radar.root.after_cancel(self._exit_job)
            except Exception:
                pass
        self._exit_job = self.radar.root.after(1800, _check)

    def _touch(self) -> None:
        self._last_seen = time.monotonic()

    def _run_on_main(self, fn):
        if self._stopping:
            raise RuntimeError('服务正在关闭')
        if self.direct or threading.current_thread() is threading.main_thread():
            return fn()
        done = threading.Event()
        box: dict[str, object] = {}
        self._queue.put((fn, done, box))
        if not done.wait(timeout=6.0):
            raise TimeoutError('主界面响应超时')
        if 'error' in box:
            raise box['error']  # type: ignore[misc]
        return box.get('result')

    def start(self) -> str:
        if self.server is not None:
            return self.url
        panel = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def _send_bytes(self, code: int, body: bytes, mime: str, cache: str = 'no-store'):
                self.send_response(code)
                self.send_header('Content-Type', mime)
                self.send_header('Cache-Control', cache)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, code: int, data: dict):
                raw = json.dumps(data, ensure_ascii=False).encode('utf8')
                self._send_bytes(code, raw, 'application/json; charset=utf-8')

            def _authed(self, qs: dict) -> bool:
                tok = self.headers.get('X-Radar-Token') or (qs.get('token', [''])[0])
                return tok == panel.token

            def do_GET(self):
                parsed = urllib.parse.urlsplit(self.path)
                qs = urllib.parse.parse_qs(parsed.query)
                if parsed.path in ('/', '/index.html'):
                    panel._touch()
                    self._send_bytes(HTTPStatus.OK, UI_FILE.read_bytes(), 'text/html; charset=utf-8')
                    return
                if parsed.path in ('/favicon.ico', '/favicon.svg', '/icon.png'):
                    file_map = {
                        '/favicon.ico': (UI_DIR / 'app.ico', 'image/x-icon'),
                        '/favicon.svg': (UI_DIR / 'icon.svg', 'image/svg+xml'),
                        '/icon.png': (UI_DIR / 'icon.png', 'image/png'),
                    }
                    asset, mime = file_map[parsed.path]
                    if asset.is_file():
                        self._send_bytes(HTTPStatus.OK, asset.read_bytes(), mime, 'private, max-age=3600')
                        return
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                if not self._authed(qs):
                    self._send_json(HTTPStatus.FORBIDDEN, {'ok': False, 'error': '无效会话令牌'})
                    return
                panel._touch()
                try:
                    if parsed.path == '/api/state':
                        data = panel._run_on_main(lambda: build_state(panel.radar))
                        self._send_json(HTTPStatus.OK, {'ok': True, 'state': data})
                        return
                    if parsed.path == '/api/map-data':
                        under = qs.get('under', ['0'])[0] in ('1', 'true', 'True')
                        data = panel._run_on_main(lambda: build_map_data(panel.radar, under))
                        self._send_json(HTTPStatus.OK, {'ok': True, 'map': data})
                        return
                    if parsed.path == '/api/quests':
                        data = panel._run_on_main(lambda: build_quests_data(panel.radar))
                        self._send_json(HTTPStatus.OK, {'ok': True, 'quests': data})
                        return
                    if parsed.path == '/api/map.jpg':
                        raw = _map_jpeg_bytes(BASE)
                        self._send_bytes(HTTPStatus.OK, raw, 'image/jpeg', 'private, max-age=3600')
                        return
                    if parsed.path.startswith('/api/spot-photo/'):
                        key = parsed.path.split('/api/spot-photo/', 1)[1]
                        if not PHOTO_KEY_RE.fullmatch(key):
                            self.send_error(HTTPStatus.BAD_REQUEST)
                            return
                        p = picture_path(key)
                        if not p.is_file():
                            self.send_error(HTTPStatus.NOT_FOUND)
                            return
                        self._send_bytes(HTTPStatus.OK, p.read_bytes(), 'image/webp', 'private, max-age=3600')
                        return
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {'ok': False, 'error': str(exc)})
                    return
                self.send_error(HTTPStatus.NOT_FOUND)

            def do_POST(self):
                parsed = urllib.parse.urlsplit(self.path)
                qs = urllib.parse.parse_qs(parsed.query)
                if not self._authed(qs):
                    self._send_json(HTTPStatus.FORBIDDEN, {'ok': False, 'error': '无效会话令牌'})
                    return
                if parsed.path == '/api/window-closed':
                    panel._run_on_main(panel._schedule_exit_check)
                    self._send_json(HTTPStatus.OK, {'ok': True})
                    return
                if parsed.path != '/api/action':
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                panel._touch()
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if length > 65536:
                        raise ValueError('请求体过大')
                    raw = self.rfile.read(length) if length else b'{}'
                    body = json.loads(raw.decode('utf8'))
                    action = str(body.get('action', ''))
                    payload = body.get('payload') or {}
                    if action == 'check_update':
                        res = check_update(APP_VERSION)
                        self._send_json(HTTPStatus.OK, {'ok': True, 'update': res})
                        return

                    def apply_and_read():
                        res = perform_action(panel.radar, action, payload)
                        return {'ok': True, **res, 'state': build_state(panel.radar)}

                    self._send_json(HTTPStatus.OK, panel._run_on_main(apply_and_read))
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {'ok': False, 'error': str(exc)})
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {'ok': False, 'error': str(exc)})

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        if not self.direct and self._drain_job is None:
            self._drain_job = self.radar.root.after(15, self._drain)
        return self.url

    @property
    def url(self) -> str:
        return f'http://127.0.0.1:{self.port}/?token={self.token}'

    def find_window(self) -> int:
        """带 O(1) 缓存定位新版 Edge 毛玻璃主窗口（含最小化态），避免 16ms 轮询反复 EnumWindows 卡顿。"""
        if self.server is None:
            return 0
        try:
            import win32gui as gui
        except ImportError:
            return 0
        if self._hwnd and gui.IsWindow(self._hwnd):
            title = gui.GetWindowText(self._hwnd) or ''
            if '白银之城 · 寻宝雷达' in title:
                return self._hwnd
        now = time.monotonic()
        if now - self._hwnd_checked < 0.8:
            return 0
        self._hwnd_checked = now
        tk_hwnd = 0
        try:
            tk_hwnd = gui.GetParent(self.radar.root.winfo_id())
        except Exception:
            pass
        found = 0

        def _enum(hwnd, _):
            nonlocal found
            if found or hwnd == tk_hwnd:
                return
            if not (gui.IsWindowVisible(hwnd) or gui.IsIconic(hwnd)):
                return
            title = gui.GetWindowText(hwnd) or ''
            if '白银之城 · 寻宝雷达' in title:
                found = hwnd

        try:
            gui.EnumWindows(_enum, None)
        except Exception:
            return 0
        self._hwnd = found
        return found

    def window_pid(self) -> int:
        """返回新版独立主窗口对应进程 PID，供跨进程切窗授权（AllowSetForegroundWindow）。"""
        hwnd = self.find_window()
        if not hwnd:
            return 0
        pid = ctypes.c_uint32(0)
        try:
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        except Exception:
            return 0
        return int(pid.value)

    def open_window(self) -> None:
        url = self.start()
        edge = find_edge()
        if edge:
            try:
                # 独立 --user-data-dir 隔离进程会话，防止提权运行时被已有普通权限 Edge 进程劫持
                profile_dir = DATA_DIR / 'edge-app'
                profile_dir.mkdir(parents=True, exist_ok=True)
                subprocess.Popen(
                    [
                        edge,
                        f'--user-data-dir={profile_dir}',
                        f'--app={url}',
                        '--window-size=1120,760',
                        '--no-first-run',
                        '--no-default-browser-check',
                    ],
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                )
                return
            except OSError:
                pass
        webbrowser.open(url)

    def stop(self) -> None:
        self._stopping = True
        for attr in ('_drain_job', '_exit_job'):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.radar.root.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)
        # 先立刻唤醒所有阻塞在 _run_on_main 的 HTTP 工作线程，彻底避免主线程 shutdown 双向死锁
        while True:
            try:
                _, done, box = self._queue.get_nowait()
            except queue.Empty:
                break
            box['error'] = RuntimeError('服务已关闭')
            done.set()
        srv = self.server
        self.server = None
        self.thread = None
        if srv is not None:
            def _close_srv():
                try:
                    srv.shutdown()
                    srv.server_close()
                except OSError:
                    pass
            if threading.current_thread() is threading.main_thread():
                t = threading.Thread(target=_close_srv, daemon=True)
                t.start()
                t.join(timeout=0.8)
            else:
                _close_srv()
