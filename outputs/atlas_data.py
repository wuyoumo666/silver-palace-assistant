"""Gucia Library 公开点位和本地雷达之间的编号转换。"""
import json
import math
import os
import re
from functools import cache
from pathlib import Path
from locator import BASE, ROOT, Fix
from quests import QIDS

DATA = json.loads((BASE/'gucia.json').read_text('utf8'))
INFO = {int(k):v for k,v in DATA['points'].items()}
INFO.update({num:{'id':key} for key,num in QIDS.items()})
# 仅旧版源码目录读取本机增量，Library 和独立 EXE 使用各自导入的地图。
LOCAL = ROOT / 'local-points'
SUPPLEMENT = {}
if BASE==ROOT and (LOCAL/'extra.json').is_file():
    SUPPLEMENT = json.loads((LOCAL/'extra.json').read_text('utf8'))
    INFO.update({int(n):record for n,(record,_) in SUPPLEMENT['add'].items()})
BY_ID = {v['id']:n for n,v in INFO.items()}
for key,notes in SUPPLEMENT.get('notes',{}).items():
    INFO[BY_ID[key]].update(notes)
FLOORS = DATA['floors']
ENTRIES = DATA['entries']
EXTRA = frozenset(DATA['extra']) - BY_ID.keys()
ALIASES = {'RR0103':'RR0102', 'EG0901':'EG0902', 'NT1201':'PP1202', 'NT1202':'PP1203'}


@cache
def picture_ids() -> frozenset[str]:
    # 导入新地图会重启程序。同一地图只需要列一次图片目录，避免每次刷新逐点查盘。
    folders = [BASE/'atlas', BASE/'puzzles']
    if SUPPLEMENT:
        folders.append(LOCAL)
    ids = set()
    for folder in folders:
        try:
            with os.scandir(folder) as files:
                ids.update(f.name[:-5].casefold() for f in files
                           if f.name.lower().endswith('.webp') and f.is_file())
        except OSError:
            continue
    return frozenset(ids)


def picture_path(key: str) -> Path:
    name = key+'.webp'
    path = BASE/'atlas'/name
    if not path.is_file():
        path = BASE/'puzzles'/name
    if SUPPLEMENT and not path.is_file():
        return LOCAL/name
    return path


def relative(a: int | None, b: int) -> str:
    """以已知点位为参照，避免把角色的平面定位当成真实高度。"""
    ref = INFO.get(a, {})
    target = INFO.get(b, {})
    if 'z' not in ref or 'z' not in target or a == b:
        return ''
    dz = target['z'] - ref['z']
    if abs(dz) <= 300:
        return '大致同高'
    return ('高' if dz>0 else '低') + f'约{round(abs(dz)/100)}米'


def entry_options(fix: Fix, num: int, x: float, y: float) -> list[str]:
    floor = INFO.get(num,{}).get('floor')
    if not floor:
        return []
    scene = FLOORS[floor]['scene']
    def cost(key: str) -> float:
        e = ENTRIES[key]
        return math.hypot(e['x']-fix.x,e['y']-fix.y) + math.hypot(e['x']-x,e['y']-y)
    return sorted((k for k,e in ENTRIES.items() if e['scene']==scene),key=cost)


def offset(fix: Fix, key: str) -> tuple[float,float,float]:
    entry = ENTRIES[key]
    x,y = entry['x']-fix.x,entry['y']-fix.y
    a = math.radians(fix.angle)
    c,s = math.cos(a),math.sin(a)
    return math.hypot(x,y),x*c-y*s,x*s+y*c


def load_progress(path: Path) -> tuple[list[int],set[str],int]:
    if path.stat().st_size > 8*1024*1024:
        raise ValueError('文件过大，请选择网站导出的进度 JSON。')
    body = json.loads(path.read_text('utf-8-sig'))
    if not isinstance(body,dict) or body.get('__idScheme') != DATA['scheme']:
        raise ValueError('编号版本不匹配，请用 Gucia 的「导出进度」。')
    done = []
    extra = set()
    matched = ignored = 0
    for key,value in body.items():
        if key in ('__idScheme','__notes'):
            continue
        if type(value) is not bool or not re.fullmatch(r'[A-Z]+[0-9]{4}',key):
            raise ValueError('无效的点位或收集状态，未导入。')
        if key not in BY_ID and key not in EXTRA:
            key = ALIASES.get(key,key)
        num = BY_ID.get(key)
        if key in EXTRA:
            matched += 1
            if value:
                extra.add(key)
        elif num is None:
            ignored += int(value)
        else:
            matched += 1
            if value:
                done.append(num)
    if not matched:
        raise ValueError('文件中没有可以对应的点位。')
    return list(dict.fromkeys(done)),extra,ignored


def export_progress(path: Path, done: list[int], extra: set[str] | None = None) -> int:
    # 网站按出现的键更新，省略未收集项和备注，防止覆盖网站已有记录。
    selected = {INFO[i]['id']:True for i in done if i in INFO}
    selected.update({key:True for key in sorted(extra or ()) if key in EXTRA})
    if not selected:
        raise ValueError('还没有能导出的已确认点位。')
    body = {'__idScheme':DATA['scheme'],**selected}
    with path.open('x',encoding='utf8') as out:
        json.dump(body,out,ensure_ascii=False,indent=2)
    return len(selected)
