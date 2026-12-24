"""游戏前台时才提交局部画面。只在内存中处理，慢帧直接丢弃。"""
import json
import queue
import struct
import subprocess
import threading
import time
from PIL import Image, ImageChops, ImageFilter
from locator import ROOT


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


def recognize(proc,parts) -> list[list[str]]:
    # Windows 在大面积留白处可能把行框上移。各区分开读，防止首行被分错区。
    lines = []
    for index,part in enumerate(parts):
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
    def __init__(self, preferred: str = 'ONNX'):
        self.preferred = preferred
        self.jobs = queue.Queue()
        self.results = queue.Queue()
        self.proc = None
        self.failed = self.closed = False
        self.busy = True
        self.engine = ''
        threading.Thread(target=self.run,daemon=True).start()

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
            self.deadline = time.monotonic()+4
            threading.Thread(target=self._watch,args=(proc,stop),daemon=True).start()
            try:
                if self.closed:
                    return
                if proc.stdout.readline().strip()!=b'READY':
                    raise RuntimeError('Windows OCR unavailable')
                self.deadline = 0.
                self.engine = 'Windows'
                def read(parts):
                    self.deadline = time.monotonic()+1.4
                    try:
                        return recognize(proc,parts)
                    finally:
                        self.deadline = 0.
                self._process(read)
            finally:
                stop.set()
                self._stop_process(proc)
                self.proc = None

    def _process(self,read):
        while not self.closed:
            if self.pending is None:
                self.busy = False
                self.pending = self.jobs.get()
            if self.pending is None or self.closed:
                break
            parts,meta = self.pending
            lines = read(parts)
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
