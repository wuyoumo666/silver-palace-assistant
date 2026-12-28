"""仅在本次运行手动开启。复用已取得的局部图，永远不向识别器提交画面。"""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime
import json
from pathlib import Path
from queue import SimpleQueue
import re
from shutil import rmtree
import time
from uuid import uuid4

from PIL import Image
from atlas_data import INFO

REGIONS = ('task', 'banner', 'reward', 'interaction')
WINDOW = 8


def point_id(num: int | None) -> str:
    code = str(INFO.get(num, {}).get('id', ''))
    return code if re.fullmatch(r'[A-Z]{2}\d{4,8}', code) else 'manual'


def tracker_state(tracker) -> dict:
    state = {'parts': tracker.parts.copy()}
    for name in ('current', 'step', 'last_goal', 'last_event', 'chest', 'chest_tier', 'watch',
                 'lock', 'safe_opening', 'street_watch', 'package_entry', 'recent', 'wall', 'scene'):
        value = getattr(tracker, name)
        if value is not None:
            state[name] = asdict(value) if is_dataclass(value) else value
    return state


def context(r, at: float, ids) -> dict:
    points = [{'num': n, 'id': point_id(n), 'category': r.plan.spots[n].category}
              for n in dict.fromkeys(ids) if n in r.plan.spots]
    return dict(at=at, session=r.scan_session, fix=asdict(r.fix) if r.fix else None,
                underground=r.under, candidates=points, tracker=tracker_state(r.tracker))


@dataclass
class Frame:
    data: dict
    images: dict[str, Image.Image]
    ocr: dict | None = None

    def write(self, folder: Path, prefix: str, origin: float) -> dict:
        files = {}
        for name, image in self.images.items():
            files[name] = f'{prefix}_{name}.png'
            image.save(folder / files[name], compress_level=1)
        row = dict(self.data, images=files,
                   time=datetime.fromtimestamp(origin+self.data['at']).isoformat(timespec='milliseconds'))
        if self.ocr is not None:
            # 识别线程只在完成后一次性发布结果。按键时仍未返回的帧也保留原图。
            result = self.ocr.copy()
            cached = result.pop('cached', ())
            row['cache_hits'] = [REGIONS[i] for i in cached]
            for key in ('raw', 'lines'):
                rows = result.pop(key, ())
                row[key] = {name: lines for i,(name,lines) in enumerate(zip(REGIONS,rows))
                            if name in self.images and (key != 'raw' or i not in cached)}
            row.update(result)
        return row


@dataclass
class Snapshot:
    summary: dict
    frames: list[Frame]
    wide: list[Frame]


class DebugCapture:
    def __init__(self, directory: Path):
        self.directory = directory
        self.frames: deque[Frame] = deque(maxlen=50)
        # 图像直记比文字扫描更频繁。独立保留数字条，避免它挤掉交互前的文字帧。
        self.wide: deque[Frame] = deque(maxlen=100)
        self.logs: deque[dict] = deque(maxlen=256)
        self.finished: SimpleQueue[tuple[str, str]] = SimpleQueue()
        # 第一次手动保存才启动线程。连续按键和补记串行写图，避免同时占用多个核心。
        self.writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix='debug-png')
        self.status = ''

    def close(self) -> None:
        self.frames.clear()
        self.wide.clear()
        self.logs.clear()
        self.writer.shutdown(wait=False)

    def trim(self, now: float) -> None:
        for frames in (self.frames, self.wide):
            while frames and frames[0].data['at'] < now-WINDOW:
                frames.popleft()
        while self.logs and self.logs[0]['at'] < now-15:
            self.logs.popleft()

    def report(self, reason: str, ids: tuple[int, ...]) -> None:
        self.logs.append(dict(at=time.monotonic(), time=datetime.now().isoformat(timespec='milliseconds'),
                              reason=reason, ids=[point_id(n) for n in ids]))

    def scan(self, r, parts: list[Image.Image | None], strip: Image.Image | None,
             meta: tuple, lock: int | None, ids: tuple[int, ...]) -> dict:
        at, _, _, _, _, tier, effect = meta
        t = r.tracker
        candidates = (r.fast_target, lock, *ids, t.lock[0] if t.lock else None,
                      t.street_watch.num if t.street_watch else None, *(t.chest[0] if t.chest else ()),
                      *(t.watch.ids if t.watch else ()))
        data = context(r, at, candidates)
        images = {key: im for key,im in zip(REGIONS,parts) if im is not None}
        data.update(tier=tier, effect=effect, skipped=[k for k in REGIONS if k not in images])
        if strip is not None:
            images['strip'] = strip
        trace = dict(engine=r.reader.engine, status='pending')
        self.frames.append(Frame(data, images, trace))
        return trace

    def reward(self, r, strip: Image.Image, prompt: bool, matched: int | None) -> None:
        obs = r.observer
        data = context(r, time.monotonic(), obs.candidates)
        data.update(engine='image', prompt_visible=prompt, reward_visible=obs.reward_visible,
                    prompt_ratio=obs.prompt_ratio, pending=obs.pending, retry_until=obs.retry_until, matched=matched)
        self.wide.append(Frame(data, {'strip_wide': strip}))

    def snapshot(self, r, trigger: str, num: int | None = None) -> Snapshot | None:
        now = time.monotonic()
        self.trim(now)
        if not self.frames and not self.wide:
            return None
        if num is None:
            last = max((q[-1].data for q in (self.frames, self.wide) if q), key=lambda d: d['at'])
            if len(last['candidates']) == 1:
                num = last['candidates'][0]['num']
        summary = dict(trigger=trigger, point=point_id(num), at=now, timestamp=time.time(),
                       window_seconds=WINDOW, tracker=tracker_state(r.tracker), logs=list(self.logs))
        return Snapshot(summary, list(self.frames), list(self.wide))

    def save(self, sample: Snapshot | None) -> bool:
        if sample is None:
            self.status = '最近 8 秒没有可保存的画面'
            return False
        try:
            self.writer.submit(self._write, sample)
        except RuntimeError:
            self.status = '现场保存失败'
            return False
        self.status = '正在保存现场…'
        return True

    def _write(self, sample: Snapshot) -> None:
        summary = sample.summary
        try:
            stamp = datetime.fromtimestamp(summary['timestamp']).strftime('%Y%m%d_%H%M%S_%f')
            target = self.directory / f"{stamp}_{summary['point']}"
            origin = summary['timestamp']-summary['at']
            self.directory.mkdir(parents=True, exist_ok=True)
            # Windows 管理员启动时，普通 mkdir 才会继承采样根目录的读取权限。
            folder = self.directory / f'.{uuid4().hex}.tmp'
            folder.mkdir()
            try:
                summary['frames'] = [f.write(folder,f'{i:03}',origin) for i,f in enumerate(sample.frames,1)]
                summary['image_frames'] = [f.write(folder,f'img{i:03}',origin) for i,f in enumerate(sample.wide,1)]
                (folder/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),'utf8')
                folder.rename(target)
            except Exception:
                rmtree(folder,ignore_errors=True)
                raise
            status = '已保存现场'
        except Exception:
            # 写盘失败不能影响进度，也不向常规诊断暴露文件名和原文。
            status = '现场保存失败，请检查权限和磁盘空间'
        self.finished.put((summary['trigger'], status))
