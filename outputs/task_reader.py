"""游戏前台时才提交局部画面。只在内存中处理，慢帧直接丢弃。"""
import ctypes
import json
import queue
import re
import struct
import subprocess
import threading
import time
import unicodedata
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter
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
    """只有常驻任务栏使用缩略图，短时横幅、奖励和交互提示按原像素比较。"""
    THUMB = (64, 48)
    MAD_LIMIT = 0.8
    PEAK_LIMIT = 8
    REFRESH = 1.0
    EXACT_REGIONS = frozenset((1, 2, 3))
    EXACT_REFRESH = 0.6

    def __init__(self):
        self.slots: dict[int, tuple[tuple[int, int], np.ndarray | bytes, list[str], float]] = {}

    def clear(self) -> None:
        self.slots.clear()

    def _thumb(self, part: Image.Image) -> np.ndarray:
        return np.asarray(part.resize(self.THUMB, Image.Resampling.BOX), dtype=np.int16)

    def check(self, parts: list[Image.Image | None], now: float) -> tuple[set[int], dict[int, np.ndarray | bytes]]:
        skip: set[int] = set()
        thumbs: dict[int, np.ndarray | bytes] = {}
        for index, part in enumerate(parts):
            if part is None:
                # 本帧没采集的区域不能当成画面未变化，也不能在恢复扫描时沿用旧字。
                self.slots.pop(index, None)
                continue
            cached = self.slots.get(index)
            if index in self.EXACT_REGIONS:
                raw = part.tobytes()
                thumbs[index] = raw
                if cached and cached[0] == part.size and now - cached[3] < self.EXACT_REFRESH and cached[1] == raw:
                    skip.add(index)
                continue
            thumb = self._thumb(part)
            thumbs[index] = thumb
            if not cached or cached[0] != part.size or now - cached[3] >= self.REFRESH:
                continue
            diff = np.abs(thumb - cached[1])
            if float(diff.mean()) < self.MAD_LIMIT and int(diff.max()) < self.PEAK_LIMIT:
                skip.add(index)
        return skip, thumbs

    def merge(self, parts: list[Image.Image | None], fresh: list[list[str]], skip: set[int],
              thumbs: dict[int, np.ndarray | bytes], now: float) -> list[list[str]]:
        merged: list[list[str]] = []
        for index, part in enumerate(parts):
            if part is None:
                merged.append([])
            elif index in skip and index in self.slots:
                merged.append(list(self.slots[index][2]))
            else:
                lines = fresh[index] if index < len(fresh) else []
                self.slots[index] = (part.size, thumbs[index], list(lines), now)
                merged.append(lines)
        return merged


def standard_contrast(part: Image.Image, scale: float = 1.) -> Image.Image:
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


def extreme3(pixels: np.ndarray, op: np.ufunc) -> np.ndarray:
    # 3×3 极值可拆成横、纵两次比较。边缘与原滤镜一样沿用最外侧像素。
    p = np.pad(pixels, 1, mode='edge')
    rows = op(p[:, :-2], p[:, 1:-1])
    op(rows, p[:, 2:], out=rows)
    result = op(rows[:-2], rows[1:-1])
    return op(result, rows[2:], out=result)


def bright_ink_table() -> np.ndarray:
    # 原图和底色都是 8 位灰度。预先算齐所有组合，避免每帧展开多张浮点图。
    floor = np.arange(256, dtype=np.float32)
    light = floor[:, None]
    ink = (light-floor-2)*306/np.maximum(10,245-floor)
    ink = np.minimum(ink,(light-110)*2)
    return (255-np.clip(ink,0,255)).astype('uint8')


BRIGHT_INK = bright_ink_table()


def enhance(part: Image.Image, scale: float = 1.) -> Image.Image:
    if scale==1:
        return standard_contrast(part)
    hist = part.histogram()
    pixels = part.width*part.height
    bg = max(range(256),key=hist.__getitem__)
    if hist[bg]>.62*pixels and bg<244 and sum(hist[:max(0,bg-45)])<50:
        # 单色底上的浅字没有深色描边，按实际可用的亮度差拉伸。
        result = part.point(lambda v:255-max(0,(v-bg)*255/max(12,250-bg)))
    elif sum(hist[140:])>.38*pixels:
        # 先去掉比背景更细的亮笔画来估算底色，白墙上不再要求笔画亮度超过 255。
        light = np.asarray(part)
        floor = extreme3(extreme3(light, np.minimum), np.maximum)
        result = Image.fromarray(BRIGHT_INK[light, floor])
    else:
        result = standard_contrast(part)
    return result.resize((round(part.width*scale),round(part.height*scale)))


def reward_region(part: Image.Image) -> Image.Image:
    # 归一化后的五行奖励，数量列每隔 42 像素有一枚亮乘号。其他排版保持整栏识别。
    if part.size!=(340,474):
        return enhance(part,1.8)
    for y in range(124,293,42):
        low,high = part.crop((267,y-8,287,y+9)).getextrema()
        if high<165 or high-low<90:
            return enhance(part,1.8)
    # 图标和过长的间隔会让 Windows 抛掉短名称（尤其是声望），或把数量排到上一行。
    region = part.crop((152,104,336,314))
    for y in range(0,210,42):
        band = region.crop((0,y,184,y+42))
        label = band.crop((0,8,111,33)).point([0]*165+[255]*91).getbbox()
        if label and label[2]<99:
            start = label[2]+1
            region.paste(0,(start,y,184,y+42))
            region.paste(band.crop((111,0,184,42)),(start,y))
    return standard_contrast(region,1.8)


def read_lines(proc,region: Image.Image) -> list[str]:
    proc.stdin.write(struct.pack('<ii',*region.size)+region.tobytes())
    proc.stdin.flush()
    rows = sorted(json.loads(proc.stdout.readline()),key=lambda x:x['y'])
    return [row['text'] for row in rows]


def parcel_boxes(ink: np.ndarray,minimum: int) -> list[tuple[int,int,int,int]]:
    ys = np.flatnonzero(ink.sum(1)>=6)
    if not len(ys):
        return []
    boxes = []
    for band in np.split(ys,np.flatnonzero(np.diff(ys)>3)+1):
        y,bottom = int(band[0]),int(band[-1])+1
        height = bottom-y
        if not 12<=height<=38:
            continue
        xs = np.flatnonzero(ink[y:bottom].sum(0)>=minimum)
        if not len(xs):
            continue
        x,right = int(xs[0]),int(xs[-1])+1
        # 较长的“未获得…”和任务分式也要完整读出，不能只让短的肯定句进入复核。
        if not 3.25*height<=right-x<=11*height:
            continue
        if x>=3 and right<=ink.shape[1]-3 and y>=2 and bottom<=ink.shape[0]-2:
            boxes.append((x-2,y-1,right+2,bottom+1))
    return boxes


def parcel_box(part: Image.Image) -> tuple[int,int,int,int] | None:
    """用亮笔画定行，送识别器的仍是原灰度。保留整行两端的任务前缀和数量。"""
    light = np.asarray(part,np.int16)
    diff = light-np.asarray(part.filter(ImageFilter.BoxBlur(2)),np.int16)
    noise = int(np.median(np.abs(diff[::4,::4])))
    ink = (light>146) & (diff>max(6,min(32,5*noise+1)))
    boxes = parcel_boxes(ink,2) if np.count_nonzero(ink.sum(1)>=6)<65 else []
    if len(boxes)==1:
        return boxes[0]
    # 墙面和路灯的亮边可能铺满奖励栏。强对比只用来定行，不能裁掉较暗的“未”或数量尾数。
    for threshold in (48,72):
        boxes = parcel_boxes((light>182) & (diff>threshold),3)
        if len(boxes)!=1:
            continue
        x,y,right,bottom = boxes[0]
        margin = 2*(bottom-y)
        start = max(0,x-margin)
        cols = np.flatnonzero(ink[y:bottom,start:right+margin].sum(0)>=2)+start
        if len(cols):
            x = max(0,min(x,int(cols[0])-2))
            right = min(part.width,max(right,int(cols[-1])+3))
        return x,y,right,bottom
    return None


class ParcelReader:
    """只复查奖励栏里的一行，不再启动整幅文字检测。"""
    def __init__(self,rec,chars: list[str]):
        self.rec,self.chars = rec,chars

    @classmethod
    def load(cls):
        model = ROOT/'ocr'/'ch_PP-OCRv4_rec_infer.onnx'
        if not model.is_file():
            return None
        try:
            import onnxruntime as ort
            opt = ort.SessionOptions()
            opt.intra_op_num_threads = 2
            opt.inter_op_num_threads = 1
            opt.add_session_config_entry('session.intra_op.allow_spinning','0')
            rec = ort.InferenceSession(str(model),sess_options=opt,providers=['CPUExecutionProvider'])
            chars = ['',*rec.get_modelmeta().custom_metadata_map['character'].splitlines(),' ']
            if len(chars)==rec.get_outputs()[0].shape[-1]:
                return cls(rec,chars)
        except Exception:
            # 可选模型不可用时仍能继续原有 Windows 识别。
            return None

    def read(self,line: Image.Image) -> str:
        width = round(48*line.width/line.height)
        gray = np.asarray(line.resize((width,48)),np.float32)/127.5-1
        tensor = np.repeat(gray[None,None],3,axis=1)
        scores = self.rec.run(None,{self.rec.get_inputs()[0].name:tensor})[0][0]
        # CTC 连续相同的字只取一次，空白符分隔的两个 1 必须保留。
        ids = scores.argmax(1)
        keep = (ids!=0) & np.r_[True,ids[1:]!=ids[:-1]]
        text = ''.join(self.chars[i] for i in ids[keep])
        confidence = [p for c,p in zip(text,scores.max(1)[keep]) if c.isalnum() and c not in 'xX']
        if not confidence or np.mean(confidence)<.90 or min(confidence)<.55 or confidence[-1]<.75:
            return ''
        return ''.join(text.split())

    @staticmethod
    def contradicts(text: str) -> bool:
        from task_tracker import package_conflict, package_reward
        return bool(package_conflict([text],review=True)
                    or (re.search(r'[×✕xX*]\d+$',text) and not package_reward([text])))

    def review(self,part: Image.Image,rows: list[str]) -> list[str] | None:
        from task_tracker import PACKAGE_NAME, chest_loot, clean, package_conflict, package_reward
        if self.rec is None or chest_loot(rows)!={} or package_conflict(rows,review=True):
            return None
        box = parcel_box(part)
        if box is None:
            return None
        try:
            text = self.read(part.crop(box))
            if package_reward([text]) or package_reward(rows):
                # 两端各保留一个字高，检查被浅色背景吞掉的否定字和尾数。宽框只提供反证。
                x,y,right,bottom = box
                pad = bottom-y
                wide = self.read(part.crop((max(0,x-pad),y,min(part.width,right+pad),bottom)))
                if wide and self.contradicts(wide):
                    text = wide
        except Exception:
            self.rec = None
            return None
        if not text:
            return None
        if self.contradicts(text):
            # 两次读数相矛盾时撤销拾取，保留反证，不能把争议行当作空栏或其他奖励。
            rest = [row for row in rows if not package_reward([row])]
            if '包' in text and not chest_loot([text]) and (rest!=rows or re.search(PACKAGE_NAME,text)):
                return [*rest,text]
            return rest
        # 左侧物品图标偶尔读成括号或图形。不能跳过汉字、数字和数量后面的任何字符。
        for _ in range(2):
            if not text or unicodedata.category(text[0]) not in ('Ps','Pe','So'):
                break
            text = text[1:]
        # 补读必须自己读齐名称和数量，不拼两次读数，也不把相似字直接改成“裹”。
        if re.fullmatch(r'(?:已?获得|已?拾取)?'+PACKAGE_NAME+r'[×✕xX*]1',text):
            if package_reward(rows):
                return rows
            # 同一行不能追加两份数量，否则残缺的“迷失包×1”会和复读结果拼成多位数。
            return [row for row in rows if '迷失包' not in clean(row)]+[text]
        return None


def review_package(proc,part: Image.Image,region: Image.Image,rows: list[str],body: str) -> list[str]:
    from task_tracker import PACKAGE_TASK, chest_loot, package_reward
    found = rows
    if not package_reward(rows):
        if not re.fullmatch(r'迷失包[^\d装]?[xX]?1',body) or re.search(r'[/／⁄∕%％]', ''.join(rows)):
            return rows
        # 白墙纹理下常漏掉“裹”，只加强这帧的细笔画，仍要求复读出全名和数量。
        found = read_lines(proc,region.point(lambda v:max(0,min(255,(v-185)*1.8+125))))
        if not package_reward(found):
            return rows
    if chest_loot(rows)!={}:
        return rows
    # 同一帧换尺度检查漏掉的尾数或分母，绝不把复读当成第二帧。
    def conflicts(image: Image.Image,scale: float) -> bool:
        trial = read_lines(proc,image.resize((round(part.width*scale),round(part.height*scale))))
        text = ''.join(''.join(trial).split())
        return bool(PACKAGE_TASK.search(text) or re.search(r'[/／⁄∕%％]|[02-9]|\d.*\d|1[℃°@Oo]',text))
    if conflicts(region,2.4) or (not re.search(r'[×✕xX*＊]', ''.join(found)) and conflicts(part,2.)):
        return [row for row in rows if not package_reward([row])]
    return found


def review_hud(proc,index: int,part: Image.Image,region: Image.Image,rows: list[str],
               parcels: ParcelReader | None = None) -> list[str]:
    # 免安装版可在地图安装前导入本模块，词表等实际识别时再加载。
    from task_tracker import (CHEST_ACTION, CODE_ACTION, LOCK_ACTION, CODE_RESULT, LOCK_RESULT,
                              CODE_OPEN, SAFE_OPEN, CODE_FAIL, NEGATIVE, POSITIVE, clean)
    body = clean(''.join(rows))
    if index==3:
        # 保留已识别的失败、取消等反证，无匹配时才用原对比度复读。
        patterns = (CHEST_ACTION,CODE_ACTION,LOCK_ACTION,CODE_RESULT,LOCK_RESULT,CODE_OPEN,SAFE_OPEN,
                    CODE_FAIL,NEGATIVE,POSITIVE)
        if not any(rx.search(body) for rx in patterns):
            return read_lines(proc,standard_contrast(part,1.6)) or rows
    elif index==2:
        if parcels and (checked:=parcels.review(part,rows)) is not None:
            return checked
        if '迷失包' in body:
            return review_package(proc,part,region,rows,body)
    return rows


def recognize(proc,parts,skip: set[int] | None = None,parcels: ParcelReader | None = None,
              raw: list[list[str]] | None = None) -> list[list[str]]:
    # Windows 在大面积留白处可能把行框上移。各区分开读，防止首行被分错区。
    skipped = skip or ()
    lines = []
    for index,part in enumerate(parts):
        low,high = (0,0) if part is None or index in skipped else part.getextrema()
        if low==high:
            lines.append([])
            continue
        scale = 2.2 if index==3 else 1.
        if index==1 and sum(part.histogram()[140:])>.38*part.width*part.height:
            scale = 1.25
        region = reward_region(part) if index==2 else enhance(part,scale)
        text = read_lines(proc,region)
        if raw is not None:
            raw[index] = text
        lines.append(review_hud(proc,index,part,region,text,parcels) if index>=2 else text)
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
        self.parcels: ParcelReader | None = None
        self.cache = RegionCache()
        self._cache_epoch = 0
        self.stats = {'frames': 0, 'regions': 0, 'skipped': 0, 'ms_total': 0.0}
        threading.Thread(target=self.run,daemon=True).start()

    def clear_cache(self) -> None:
        self._cache_epoch += 1

    @property
    def parcel_ready(self) -> bool:
        return self.parcels is not None and self.parcels.rec is not None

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
                # 利用 PowerShell 启动时间加载可选的包裹模型，避免串行等待。
                self.parcels = ParcelReader.load()
                if proc.stdout.readline().strip()!=b'READY':
                    raise RuntimeError('Windows OCR unavailable')
                # 空白图片不会触发首行文字的初始化。合成行只预热管道，不进帧缓存和结果队列。
                sample = Image.new('L',(300,96),255)
                ImageDraw.Draw(sample).text((16,16),'Test 23456',font_size=34,fill=0)
                self.deadline = time.monotonic()+1.4
                read_lines(proc,sample)
                self.deadline = 0.
                self.engine = 'Windows'
                def read(parts,skip,raw):
                    if len(skip)==len(parts):
                        return [[] for _ in parts]
                    self.deadline = time.monotonic()+1.4
                    try:
                        return recognize(proc,parts,skip,self.parcels,raw)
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
            parts,meta,trace = self.pending
            if seen_epoch != self._cache_epoch:
                self.cache.clear()
                seen_epoch = self._cache_epoch
            started = time.monotonic()
            skip, thumbs = self.cache.check(parts, started)
            raw = [[] for _ in parts] if trace is not None else None
            fresh = read(parts, skip, raw)
            lines = self.cache.merge(parts, fresh, skip, thumbs, time.monotonic())
            self.stats['frames'] += 1
            self.stats['regions'] += len(thumbs)
            self.stats['skipped'] += len(skip)
            ms = (time.monotonic() - started) * 1000
            self.stats['ms_total'] += ms
            if trace is not None:
                trace.update(status='done', engine=self.engine, ms=round(ms,2),
                             cached=sorted(skip), raw=raw, lines=lines)
            self.pending = None
            del parts,trace,raw
            if not self.closed:
                self.results.put((lines,meta))

    def _offline(self):
        from offline_ocr import OfflineOCR
        offline = OfflineOCR()
        parcels = ParcelReader(offline.rec,offline.chars)
        self.parcels = parcels
        self.engine = 'ONNX'
        def read(parts,skip,raw):
            rows = offline.recognize(parts,skip,raw)
            if len(parts)>2 and parts[2] is not None and 2 not in skip:
                checked = parcels.review(parts[2],rows[2])
                if checked is not None:
                    rows[2] = checked
            return rows
        self._process(read)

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

    def submit(self,parts,meta,trace: dict | None = None):
        if not (self.busy or self.failed or self.closed):
            self.busy = True
            self.jobs.put((parts,meta,trace))

    def close(self):
        self.closed = True
        self.jobs.put(None)
        proc = self.proc
        if proc:
            self._stop_process(proc)
