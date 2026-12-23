"""游戏前台时才提交局部画面。只在内存中处理，慢帧直接丢弃。"""
import json
import queue
import struct
import subprocess
import threading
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
    def __init__(self):
        self.jobs = queue.Queue()
        self.results = queue.Queue()
        self.proc = None
        self.failed = self.closed = False
        self.busy = True
        threading.Thread(target=self.run,daemon=True).start()

    def run(self):
        try:
            with subprocess.Popen(['powershell.exe','-NoLogo','-NoProfile','-NonInteractive',
                                   '-File',str(OCR_SCRIPT)],stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                  creationflags=subprocess.CREATE_NO_WINDOW) as proc:
                self.proc = proc
                if proc.stdout.readline().strip()!=b'READY':
                    raise RuntimeError('OCR unavailable')
                self.busy = False
                while not self.closed:
                    job = self.jobs.get()
                    if job is None:
                        break
                    parts,meta = job
                    lines = recognize(proc,parts)
                    del parts,job
                    self.results.put((lines,meta))
                    self.busy = False
        except (OSError,RuntimeError,ValueError,KeyError,TypeError):
            self.failed = not self.closed
        finally:
            self.proc = None

    def submit(self,parts,meta):
        if not (self.busy or self.failed or self.closed):
            self.busy = True
            self.jobs.put((parts,meta))

    def close(self):
        self.closed = True
        self.jobs.put(None)
        proc = self.proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
