"""游戏前台时才提交局部画面。只在内存中处理，慢帧直接丢弃。"""
import json
import queue
import struct
import subprocess
import threading
from locator import BASE


def recognize(proc,parts) -> list[list[str]]:
    # Windows 在大面积留白处可能把行框上移。三块分开读，防止首行被分错区。
    lines = []
    for part in parts:
        region = part.point(lambda v: min(255,max(0,(220-v)*3)))
        proc.stdin.write(struct.pack('<ii',*region.size)+region.tobytes())
        proc.stdin.flush()
        rows = sorted(json.loads(proc.stdout.readline()),key=lambda x:x['y'])
        lines.append([row['text'] for row in rows])
    return lines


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
                                   '-File',str(BASE/'read_tasks.ps1')],stdin=subprocess.PIPE,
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
