"""第二批零依赖扩展能力：采集物刷新倒计时、多存档切换、路线分享码与手动版本检查。"""
from __future__ import annotations

import base64
import json
import re
import shutil
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

APP_VERSION = '0.4.0'
REPO_SLUG = 'wuyoumo666/silver-palace-assistant'
RELEASE_API = f'https://api.github.com/repos/{REPO_SLUG}/releases/latest'
RELEASE_PAGE = f'https://github.com/{REPO_SLUG}/releases'
MIRROR_PAGE = f'https://ghfast.top/{RELEASE_PAGE}'

# 可刷新采集物默认周期（小时）；独立存储在 respawn.json，不改动 progress.json
RESPAWN_HOURS: dict[str, int] = {
    '槲寄生': 24,
    '液银': 24,
    '小罐螺': 24,
    '白砂': 24,
    '电激核心': 24,
    '花束': 24,
}
PROFILE_FILES = (
    'progress.json',
    'inferred.json',
    'deferred.json',
    'respawn.json',
    'keep_visible.json',
    'auto_records.json',
    'linked_mechanisms.json',
    'quest_state.json',
    'gucia_extra.json',
)
INVALID_NAME = re.compile(r'[\\/:*?"<>|\r\n\t]|\.\.')


def _atomic_write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False), 'utf8')
    tmp.replace(path)


class RespawnStore:
    """独立管理可刷新采集物的冷却时间，到期自动恢复显示。"""

    def __init__(self, path: Path):
        self.path = path
        self.records: dict[int, dict] = {}
        self.load()

    def load(self) -> None:
        self.records.clear()
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text('utf8'))
            if not isinstance(raw, dict):
                return
            for k, v in raw.items():
                if not isinstance(v, dict):
                    continue
                sid = int(k)
                ts = float(v.get('ts', 0))
                ttl = int(v.get('ttl', 86400))
                cat = str(v.get('cat', ''))
                if ts > 0 and ttl > 0:
                    self.records[sid] = {'ts': ts, 'ttl': ttl, 'cat': cat}
        except (OSError, ValueError, TypeError):
            self.records.clear()

    def save(self) -> None:
        if not self.records and not self.path.exists():
            return
        data = {str(k): v for k, v in sorted(self.records.items())}
        try:
            _atomic_write(self.path, data)
        except OSError:
            pass

    def mark(self, spot_id: int, category: str, ttl: int | None = None, now: float | None = None) -> float:
        hours = RESPAWN_HOURS.get(category, 24)
        seconds = max(1, int(ttl if ttl is not None else hours * 3600))
        stamp = float(time.time() if now is None else now)
        self.records[int(spot_id)] = {'ts': stamp, 'ttl': seconds, 'cat': category}
        self.save()
        return stamp + seconds

    def reset(self, spot_id: int) -> bool:
        if int(spot_id) not in self.records:
            return False
        del self.records[int(spot_id)]
        self.save()
        return True

    def prune(self, now: float | None = None) -> list[int]:
        cur = float(time.time() if now is None else now)
        expired = [sid for sid, rec in self.records.items() if cur >= rec['ts'] + rec['ttl']]
        if expired:
            for sid in expired:
                self.records.pop(sid, None)
            self.save()
        return sorted(expired)

    def hidden_ids(self, now: float | None = None) -> set[int]:
        self.prune(now)
        return set(self.records.keys())

    def entries(self, spots: dict | None = None, now: float | None = None) -> list[dict]:
        cur = float(time.time() if now is None else now)
        self.prune(cur)
        rows = []
        for sid, rec in self.records.items():
            left = max(0, int(round(rec['ts'] + rec['ttl'] - cur)))
            spot = spots.get(sid) if spots else None
            rows.append({
                'id': sid,
                'category': rec['cat'] or (spot.category if spot else ''),
                'name': spot.name if spot else f'采集点 {sid}',
                'color': spot.color if spot else '#85e0be',
                'remaining': left,
                'ttl': rec['ttl'],
            })
        rows.sort(key=lambda r: (r['remaining'], r['id']))
        return rows


class ProfileStore:
    """本地多账号进度档管理（单账号零入侵，首次新建/切换时才创建 profiles/）。"""

    def __init__(self, state_dir: Path):
        self.state_dir = state_dir
        self.root = state_dir / 'profiles'
        self.index_path = self.root / 'index.json'
        self.active = '主号'
        self.meta: dict[str, dict] = {'主号': {'note': '默认本地进度', 'updated': ''}}
        self._done_cache: dict[str, tuple[int, int, int]] = {}
        self._load()

    def _load(self) -> None:
        if not self.index_path.is_file():
            return
        try:
            raw = json.loads(self.index_path.read_text('utf8'))
            if isinstance(raw, dict):
                active = str(raw.get('active', '主号')).strip() or '主号'
                items = raw.get('items')
                if isinstance(items, dict) and items:
                    self.meta = {str(k): dict(v) for k, v in items.items() if isinstance(v, dict)}
                self.active = active if active in self.meta else next(iter(self.meta))
        except (OSError, ValueError, TypeError):
            pass

    def _save_index(self) -> None:
        _atomic_write(self.index_path, {'active': self.active, 'items': self.meta})

    @staticmethod
    def validate_name(name: str) -> str:
        clean = name.strip()
        if not clean or len(clean) > 24 or INVALID_NAME.search(clean):
            raise ValueError('存档名需为 1~24 个有效字符，不能包含路径符号')
        return clean

    def _snapshot_current(self, name: str) -> None:
        folder = self.root / name
        folder.mkdir(parents=True, exist_ok=True)
        for fname in PROFILE_FILES:
            src = self.state_dir / fname
            dst = folder / fname
            if src.is_file():
                shutil.copy2(src, dst)
            elif dst.exists():
                dst.unlink()
        self.meta.setdefault(name, {'note': '', 'updated': ''})
        self.meta[name]['updated'] = time.strftime('%m-%d %H:%M')

    def _restore_to_state(self, name: str) -> None:
        folder = self.root / name
        for fname in PROFILE_FILES:
            src = folder / fname
            dst = self.state_dir / fname
            if src.is_file():
                shutil.copy2(src, dst)
            elif dst.exists():
                dst.unlink()

    def _done_count(self, name: str) -> int:
        target = (self.state_dir / 'progress.json') if name == self.active else (self.root / name / 'progress.json')
        try:
            st = target.stat()
        except OSError:
            self._done_cache.pop(name, None)
            return 0
        cached = self._done_cache.get(name)
        if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            return cached[2]
        try:
            data = json.loads(target.read_text('utf8'))
            count = len(data) if isinstance(data, list) else 0
            self._done_cache[name] = (st.st_mtime_ns, st.st_size, count)
            return count
        except (OSError, ValueError):
            return 0

    def list_profiles(self) -> list[dict]:
        rows = []
        for name, info in self.meta.items():
            rows.append({
                'id': name,
                'active': name == self.active,
                'done': self._done_count(name),
                'note': info.get('note', ''),
                'updated': info.get('updated', '') or ('当前使用' if name == self.active else '未记录'),
            })
        return rows

    def create(self, name: str, note: str = '') -> str:
        clean = self.validate_name(name)
        if clean in self.meta:
            raise ValueError(f'存档「{clean}」已存在')
        self._snapshot_current(self.active)
        folder = self.root / clean
        folder.mkdir(parents=True, exist_ok=True)
        self.meta[clean] = {'note': note.strip()[:32] or '新建本地存档', 'updated': time.strftime('%m-%d %H:%M')}
        self._save_index()
        return clean

    def switch(self, name: str) -> str:
        clean = self.validate_name(name)
        if clean not in self.meta:
            raise ValueError(f'未找到存档「{clean}」')
        if clean == self.active:
            return clean
        self._snapshot_current(self.active)
        self._restore_to_state(clean)
        self.active = clean
        self._save_index()
        return clean


def encode_share_code(selected: list[str] | set[str], route: list[int] | None = None) -> str:
    """将筛选类别和可选自定义路线压缩为 SP1- 短码（零服务器成本）。"""
    payload: dict[str, object] = {'v': 1, 'sel': sorted({str(x) for x in selected if x})}
    if route:
        payload['route'] = [int(n) for n in route[:64]]
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf8')
    packed = zlib.compress(raw, level=9)
    token = base64.urlsafe_b64encode(packed).decode('ascii').rstrip('=')
    return 'SP1-' + token


def decode_share_code(code: str, valid_categories: set[str] | list[str] | None = None) -> dict[str, list]:
    """解析 SP1- 短码，并校验数据结构与合法点位分类。"""
    text = (code or '').strip()
    if not text.startswith('SP1-'):
        raise ValueError('分享码需以 SP1- 开头')
    body = text[4:]
    if not body or len(body) > 8192:
        raise ValueError('分享码长度异常')
    pad = '=' * (-len(body) % 4)
    try:
        compressed = base64.urlsafe_b64decode(body + pad)
        raw = zlib.decompress(compressed)
        if len(raw) > 32768:
            raise ValueError('分享码内容过大')
        data = json.loads(raw.decode('utf8'))
    except Exception as exc:
        raise ValueError('分享码已损坏或格式无效') from exc
    if not isinstance(data, dict) or data.get('v') != 1:
        raise ValueError('不支持的分享码版本')
    sel = data.get('sel', [])
    if not isinstance(sel, list):
        raise ValueError('分享码缺少有效筛选列表')
    valid_set = set(valid_categories) if valid_categories is not None else None
    cleaned_sel = [str(x) for x in sel if isinstance(x, str) and (valid_set is None or x in valid_set)]
    route_raw = data.get('route', [])
    cleaned_route = [int(n) for n in route_raw[:64] if isinstance(n, int)] if isinstance(route_raw, list) else []
    return {'selected': list(dict.fromkeys(cleaned_sel)), 'route': cleaned_route}


def parse_version(tag: str) -> tuple[int, ...]:
    nums = re.findall(r'\d+', tag or '')
    return tuple(int(n) for n in nums[:4]) or (0,)


def check_update(current: str = APP_VERSION, timeout: float = 5.0, opener=None) -> dict[str, object]:
    """仅由用户手动点击触发，检查 GitHub 最新 Release；失败自动提供镜像与下载页。"""
    req = urllib.request.Request(
        RELEASE_API,
        headers={'Accept': 'application/vnd.github+json', 'User-Agent': f'SilverPalaceAssistant/{current}'},
    )
    fetch = opener or urllib.request.urlopen
    try:
        with fetch(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode('utf8'))
        latest_tag = str(body.get('tag_name') or '').strip()
        if not latest_tag:
            raise ValueError('未解析到版本号')
        has_new = parse_version(latest_tag) > parse_version(current)
        html_url = str(body.get('html_url') or RELEASE_PAGE)
        notes = str(body.get('name') or '').strip()
        return {
            'ok': True,
            'current': current,
            'latest': latest_tag.lstrip('vV'),
            'has_update': has_new,
            'url': html_url,
            'mirror_url': f'https://ghfast.top/{html_url}' if html_url.startswith('https://github.com/') else MIRROR_PAGE,
            'notes': notes,
            'error': '',
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {
            'ok': False,
            'current': current,
            'latest': '',
            'has_update': False,
            'url': RELEASE_PAGE,
            'mirror_url': MIRROR_PAGE,
            'notes': '',
            'error': f'连接 GitHub 失败（{type(exc).__name__}），可直接打开下载页或镜像页查看',
        }
