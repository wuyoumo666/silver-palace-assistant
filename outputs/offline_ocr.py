"""离线识别水平 HUD 文字。"""
from pathlib import Path
import re

import numpy as np
from PIL import Image
from locator import ROOT


def runs(bits):
    edges = np.flatnonzero(np.diff(bits, prepend=False, append=False))
    return zip(edges[::2],edges[1::2])


def reward_text(text: str, scores: np.ndarray) -> str:
    text = re.sub(r'^[蛊盘金盗]司(?=\s*[×xX]?\s*\d)','盎司',text)
    # 四位整千数后偶尔多读一个背景笔画。只丢弃不可靠的金额，不截尾猜数。
    if re.fullmatch(r'盎司[×xX][124]000[1-9]',text):
        ids = scores.argmax(axis=1)
        confidence = scores.max(axis=1)[(ids!=0) & (ids!=np.r_[-1,ids[:-1]])]
        if len(confidence)==len(text) and min(confidence[-5:-1])>=.90 and confidence[-1]<.50:
            return '盎司'
    text = re.sub(r'^反应金晶体(?=\s*[×xX]?\s*\d)','反应釜晶体',text)
    # ONNX 有时把左侧图标与「产望」一起读进名称。
    return re.sub(r'^塑产望(?=\s*[×xX]?\s*\d)','声望',text)


def lines(prob: np.ndarray, region: Image.Image):
    # 检测图只覆盖字心，左右和上下都要留出笔画，同行分开的奖励名和数字一起读。
    mask = prob > .32
    sy,sx = region.height / len(mask),region.width / mask.shape[1]
    for y,end in runs(mask.sum(1)>=3):
        if end-y<3:
            continue
        occupied = np.flatnonzero(mask[y:end].any(axis=0))
        x,last = occupied[0],occupied[-1]+1
        scores = prob[y:end][mask[y:end]]
        if last-x<6 or scores.mean()<.51:
            continue
        pad = max(3,(end-y)*.65)
        box = (max(0,round((x-pad)*sx)),max(0,round((y-pad)*sy)),
               min(region.width,round((last+pad)*sx)),min(region.height,round((end+pad)*sy)))
        yield region.crop(box)


class OfflineOCR:
    def __init__(self, directory: Path = ROOT/'ocr'):
        import onnxruntime as ort
        def session(kind: str):
            opt = ort.SessionOptions()
            opt.intra_op_num_threads = 2
            opt.inter_op_num_threads = 1
            opt.add_session_config_entry('session.intra_op.allow_spinning','0')
            # 检测图随裁边频繁改变尺寸，不为每种尺寸保留内存分配方案。仍复用内存池。
            opt.enable_mem_pattern = kind!='det'
            model = directory/f'ch_PP-OCRv4_{kind}_infer.onnx'
            return ort.InferenceSession(str(model),sess_options=opt,providers=['CPUExecutionProvider'])
        self.det = session('det')
        self.rec = session('rec')
        alphabet = self.rec.get_modelmeta().custom_metadata_map['character'].splitlines()
        self.chars = ['',*alphabet,' ']
        if len(self.chars)!=self.rec.get_outputs()[0].shape[-1]:
            raise ValueError('识别模型字典不匹配')
        self._warmup()

    def _warmup(self) -> None:
        # 启动时用最小空张量预热，避免游戏前台首帧因内存池与算子冷启动超时。
        try:
            self.det.run(None,{self.det.get_inputs()[0].name:np.zeros((1,3,32,32),dtype=np.float32)})
            self.rec.run(None,{self.rec.get_inputs()[0].name:np.zeros((1,3,48,96),dtype=np.float32)})
        except Exception:
            pass

    def detect(self, parts, *, side_by_side: bool = False):
        # 将各区拼成同一张检测图，留白隔开，检测后按原区域拆回。
        canvas = Image.new('L',(768,512),255)
        boxes = []
        # 两区竖排裁白边后过窄，容易截掉交互文字笔画。按 32 像素步长平移到奖励区左侧。
        prompt = (272,83) if side_by_side else (528,339)
        for part,(x,y) in zip(parts,((8,8),(8,253),(528,8),prompt)):
            if part is None:
                boxes.append(None)
                continue
            image = part.resize((round(part.width*.65),round(part.height*.65)))
            canvas.paste(image,(x,y))
            boxes.append((x,y,x+image.width,y+image.height))
        # 只裁掉拼图外侧的留白。按检测网络的步长对齐，原图文字大小和行坐标不变。
        area = canvas.point([255]*245+[0]*11).getbbox()
        if not area:
            return
        left,top,right,bottom = area
        x0,y0 = max(0,(left-32)//32*32),max(0,(top-32)//32*32)
        x1,y1 = min(canvas.width,(right+63)//32*32),min(canvas.height,(bottom+63)//32*32)
        data = np.asarray(canvas.crop((x0,y0,x1,y1)),dtype=np.float32)
        data /= 255
        rgb = np.empty((3,*data.shape),dtype=np.float32)
        for channel,m,s in zip(rgb,(.485,.456,.406),(.229,.224,.225)):
            np.subtract(data,m,out=channel)
            channel /= s
        pred = self.det.run(None,{self.det.get_inputs()[0].name:rgb[None]})[0][0,0]
        mask = np.zeros((canvas.height,canvas.width),dtype=pred.dtype)
        mask[y0:y1,x0:x1] = pred
        for i,box in enumerate(boxes):
            if box is None:
                continue
            x,y,right,bottom = box
            for line in lines(mask[y:bottom,x:right],parts[i]):
                yield i,line

    def decode(self, scores: np.ndarray) -> str:
        ids = scores.argmax(axis=1)
        keep = (ids!=0) & (ids!=np.roll(ids,1))
        keep[0] = ids[0]!=0
        if not keep.any() or scores.max(axis=1)[keep].mean()<.60:
            return ''
        return ''.join(self.chars[n] for n in ids[keep]).strip()

    @staticmethod
    def prepare(part: Image.Image) -> Image.Image | None:
        from task_reader import enhance
        low,high = part.getextrema()
        if low==high:
            return None
        region = enhance(part)
        # 增强后是白底暗字，保留细灰笔画。大区的门槛也不超过一个小字。
        ink = sum(region.histogram()[:245])
        if ink < min(24,max(8,region.width*region.height*.0001)):
            return None
        return region

    def recognize(self, parts: list[Image.Image | None], skip: set[int] | None = None,
                  raw: list[list[str]] | None = None) -> list[list[str]]:
        skipped = skip or ()
        regions = [None if p is None or i in skipped else self.prepare(p) for i,p in enumerate(parts)]
        result = [[] for _ in parts]
        if not any(regions):
            return result
        side_by_side = len(parts)==4 and parts[0] is None and parts[1] is None and all(regions[2:])
        crops = list(self.detect(regions,side_by_side=side_by_side))
        for offset in range(0,min(len(crops),24),6):
            batch = crops[offset:offset+6]
            widths = [min(640,max(16,round(48*line.width/line.height))) for _,line in batch]
            tensor = np.zeros((len(batch),3,48,max(96,max(widths))),dtype=np.float32)
            for j,((_,line),width) in enumerate(zip(batch,widths)):
                tensor[j,:,:,:width] = np.asarray(line.resize((width,48)),dtype=np.float32)/127.5-1
            predictions = self.rec.run(None,{self.rec.get_inputs()[0].name:tensor})[0]
            for (index,_),scores in zip(batch,predictions):
                if text:=self.decode(scores):
                    if raw is not None:
                        raw[index].append(text)
                    if index==2:
                        text = reward_text(text,scores)
                    if index==3:
                        text = text.replace('开启定箱','开启宝箱')
                    result[index].append(text)
        return result
