"""游戏前台时才提交局部画面。只在内存中处理，慢帧直接丢弃。"""
import ctypes
import json
import queue
import struct
import subprocess
import threading
import time
import numpy as np
from PIL import Image, ImageChops, ImageFilter
from locator import ROOT


def disable_power_throttling(handle: int | None = None) -> bool:
    """关闭 Windows 后台效率模式（EcoQoS），避免游戏前台时 OCR 线程被压进能效小核。"""
    try:
        class _PowerThrottling(ctypes.Structure):
            _fields_ = [('Version', ctypes.c_uint32),
                        ('ControlMask', ctypes.c_uint32),
                        ('StateMask', ctypes.c_uint32)]
        state = _PowerThrottling(1, 1, 0)
        kernel32 = ctypes.windll.kernel32
        target = kernel32.GetCurrentProcess() if handle is None else ctypes.c_void_p(int(handle))
        return bool(kernel32.SetProcessInformation(target, 4, ctypes.byref(state), ctypes.sizeof(state)))
    except (OSError, AttributeError, ValueError, TypeError):
        return False


class RegionCache:
    """按 OCR 区域做轻量帧差过滤，画面未变化时复用上次识别结果，双引擎共用。"""
    THUMB = (64, 48)
    MAD_LIMIT = 1.5
    PEAK_LIMIT = 14
    REFRESH = 2.0

    def __init__(self):
        self.slots: dict[int, tuple[tuple[int, int], np.ndarray, list[str], float]] = {}

    def clear(self) -> None:
        self.slots.clear()

    def _thumb(self, part: Image.Image) -> np.ndarray:
        return np.asarray(part.resize(self.THUMB, Image.Resampling.BOX), dtype=np.int16)

    def check(self, parts: list[Image.Image], now: float) -> tuple[set[int], dict[int, np.ndarray]]:
        skip: set[int] = set()
        thumbs: dict[int, np.ndarray] = {}
        for index, part in enumerate(parts):
            thumb = self._thumb(part)
            thumbs[index] = thumb
            cached = self.slots.get(index)
            if not cached or cached[0] != part.size or now - cached[3] >= self.REFRESH:
                continue
            diff = np.abs(thumb - cached[1])
            if float(diff.mean()) < self.MAD_LIMIT and int(diff.max()) < self.PEAK_LIMIT:
                skip.add(index)
        return skip, thumbs

    def merge(self, parts: list[Image.Image], fresh: list[list[str]], skip: set[int],
              thumbs: dict[int, np.ndarray], now: float) -> list[list[str]]:
        merged: list[list[str]] = []
        for index, part in enumerate(parts):
            if index in skip and index in self.slots:
                merged.append(list(self.slots[index][2]))
            else:
                lines = fresh[index] if index < len(fresh) else []
                self.slots[index] = (part.size, thumbs[index], list(lines), now)
                merged.append(lines)
        return merged


def enhance(part: Image.Image, scale: float = 1.) -> Image.Image:
    # 暗底提示直接反色，避免局部增强把粗笔画挖空。
    histogram = part.histogram()
    pixels = part.width*part.height
    if sum(histogram[:110]) > pixels*.96 and sum(histogram[85:195]) < pixels*.015:
        return part.point(lambda v: min(255,max(0,(220-v)*3)))
    # 白墙前提高笔画相对周围背景的亮度要求，压掉成片的反光。
    mean = part.filter(ImageFilter.BoxBlur(4))
    background = mean.point(lambda v: max(v+6,round(v*1.35)-42))
    edges = ImageChops.subtract(part,background).point(lambda v:v*5)
    white = part.point(lambda v:max(0,(v-110)*3))
    result = ImageChops.invert(ImageChops.darker(edges,white))
    return result.resize((round(part.width*scale),round(part.height*scale))) if scale!=1 else result


def read_lines(proc,region: Image.Image) -> list[str]:
    proc.stdin.write(struct.pack('<ii',*region.size)+region.tobytes())
    proc.stdin.flush()
    rows = sorted(json.loads(proc.stdout.readline()),key=lambda x:x['y'])
    return [row['text'] for row in rows]


def recognize(proc,parts,skip: set[int] | None = None) -> list[list[str]]:
    # Windows 在大面积留白处可能把行框上移。各区分开读，防止首行被分错区。
    skipped = skip or ()
    lines = []
    for index,part in enumerate(parts):
        if index in skipped:
            lines.append([])
            continue
        region = enhance(part,1.6 if index>=2 else 1.)
        text = read_lines(proc,region)
        # 缩放后的细字有时只剩一个“启”。仅在交互栏出现残字时重读同一帧。
        if index==3 and region.size!=part.size and text and sum(c.isalnum() for c in ''.join(text))<2:
            retry = read_lines(proc,enhance(part,1.7))
            if retry:
                text = retry
        lines.append(text)
    return lines


OCR_SCRIPT = ROOT / 'read_tasks.ps1'


class Reader:
    def __init__(self, preferred: str = 'Windows'):
        self.preferred = preferred
        self.jobs = queue.Queue()
        self.results = queue.Queue()
        self.proc = None
        self.failed = self.closed = False
        self.busy = True
        self.engine = ''
        self.cache = RegionCache()
        self._cache_epoch = 0
        self.stats = {'frames': 0, 'regions': 0, 'skipped': 0, 'ms_total': 0.0}
        threading.Thread(target=self.run,daemon=True).start()

    def clear_cache(self) -> None:
        self._cache_epoch += 1

    def _watch(self, proc, stop):
        # readline 在 Windows 管道上没有超时。只终止由本 Reader 启动的子进程。
        while not stop.wait(.12):
            if self.deadline and time.monotonic()>self.deadline:
                self._stop_process(proc)
                return

    @staticmethod
    def _stop_process(proc):
        try:
            if proc.poll() is None:
                proc.terminate()
        except OSError:
            pass

    def _windows(self):
        stop = threading.Event()
        with subprocess.Popen(['powershell.exe','-NoLogo','-NoProfile','-NonInteractive',
                               '-File',str(OCR_SCRIPT)],stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            self.proc = proc
            disable_power_throttling(getattr(proc,'_handle',None))
            self.deadline = time.monotonic()+4
            threading.Thread(target=self._watch,args=(proc,stop),daemon=True).start()
            try:
                if self.closed:
                    return
                if proc.stdout.readline().strip()!=b'READY':
                    raise RuntimeError('Windows OCR unavailable')
                self.deadline = 0.
                self.engine = 'Windows'
                def read(parts,skip):
                    if len(skip)==len(parts):
                        return [[] for _ in parts]
                    self.deadline = time.monotonic()+1.4
                    try:
                        return recognize(proc,parts,skip)
                    finally:
                        self.deadline = 0.
                self._process(read)
            finally:
                stop.set()
                self._stop_process(proc)
                self.proc = None

    def _process(self,read):
        self.cache.clear()
        seen_epoch = self._cache_epoch
        while not self.closed:
            if self.pending is None:
                self.busy = False
                self.pending = self.jobs.get()
            if self.pending is None or self.closed:
                break
            parts,meta = self.pending
            if seen_epoch != self._cache_epoch:
                self.cache.clear()
                seen_epoch = self._cache_epoch
            started = time.monotonic()
            skip, thumbs = self.cache.check(parts, started)
            fresh = read(parts, skip)
            lines = self.cache.merge(parts, fresh, skip, thumbs, time.monotonic())
            self.stats['frames'] += 1
            self.stats['regions'] += len(parts)
            self.stats['skipped'] += len(skip)
            self.stats['ms_total'] += (time.monotonic() - started) * 1000
            self.pending = None
            del parts
            if not self.closed:
                self.results.put((lines,meta))

    def _offline(self):
        from offline_ocr import OfflineOCR
        offline = OfflineOCR()
        self.engine = 'ONNX'
        self._process(offline.recognize)

    def run(self):
        disable_power_throttling()
        self.pending = None
        order = (self._offline,self._windows) if self.preferred=='ONNX' else (self._windows,self._offline)
        try:
            for start in order:
                if self.closed:
                    return
                try:
                    start()
                    return
                except Exception:
                    # 保留原帧和采集时间，只转交备用引擎一次，主线程仍会拒绝过期结果。
                    self.busy = True
                    self.engine = ''
            self.failed = not self.closed
        finally:
            self.pending = None
            self.proc = None

    def submit(self,parts,meta):
        if not (self.busy or self.failed or self.closed):
            self.busy = True
            self.jobs.put((parts,meta))

    def close(self):
        self.closed = True
        self.jobs.put(None)
        proc = self.proc
        if proc:
            self._stop_process(proc)
