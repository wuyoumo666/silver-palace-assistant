"""离线识别水平 HUD 文字。只在 Windows OCR 不可用时载入模型。"""
from pathlib import Path
import re

import numpy as np
from PIL import Image
from locator import ROOT


def runs(bits):
    edges = np.flatnonzero(np.diff(bits, prepend=False, append=False))
    return zip(edges[::2],edges[1::2])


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
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = 2
        opt.inter_op_num_threads = 1
        opt.enable_cpu_mem_arena = False
        opt.add_session_config_entry('session.intra_op.allow_spinning','0')
        def session(kind):
            model = directory/f'ch_PP-OCRv4_{kind}_infer.onnx'
            return ort.InferenceSession(str(model),sess_options=opt,providers=['CPUExecutionProvider'])
        self.det = session('det')
        self.rec = session('rec')
        alphabet = self.rec.get_modelmeta().custom_metadata_map['character'].splitlines()
        self.chars = ['',*alphabet,' ']
        if len(self.chars)!=self.rec.get_outputs()[0].shape[-1]:
            raise ValueError('识别模型字典不匹配')

    def detect(self, parts):
        # 将各区拼成同一张检测图，留白隔开，检测后按原区域拆回。
        canvas = Image.new('L',(768,512),255)
        boxes = []
        for part,(x,y) in zip(parts,((8,8),(8,253),(528,8),(528,339))):
            image = part.resize((round(part.width*.65),round(part.height*.65)))
            canvas.paste(image,(x,y))
            boxes.append((x,y,x+image.width,y+image.height))
        data = np.asarray(canvas,dtype=np.float32)/255
        rgb = np.stack([(data-m)/s for m,s in zip((.485,.456,.406),(.229,.224,.225))])
        pred = self.det.run(None,{self.det.get_inputs()[0].name:rgb[None]})[0][0,0]
        for i,(x,y,right,bottom) in enumerate(boxes):
            for line in lines(pred[y:bottom,x:right],parts[i]):
                yield i,line

    def decode(self, scores: np.ndarray) -> str:
        ids = scores.argmax(axis=1)
        keep = (ids!=0) & (ids!=np.roll(ids,1))
        keep[0] = ids[0]!=0
        if not keep.any() or scores.max(axis=1)[keep].mean()<.60:
            return ''
        return ''.join(self.chars[n] for n in ids[keep]).strip()

    def recognize(self, parts: list[Image.Image]) -> list[list[str]]:
        from task_reader import enhance
        regions = [enhance(p) for p in parts]
        result = [[] for _ in parts]
        crops = list(self.detect(regions))
        for offset in range(0,min(len(crops),24),6):
            batch = crops[offset:offset+6]
            widths = [min(640,max(16,round(48*line.width/line.height))) for _,line in batch]
            tensor = np.zeros((len(batch),3,48,max(96,max(widths))),dtype=np.float32)
            for j,((_,line),width) in enumerate(zip(batch,widths)):
                tensor[j,:,:,:width] = np.asarray(line.resize((width,48)),dtype=np.float32)/127.5-1
            predictions = self.rec.run(None,{self.rec.get_inputs()[0].name:tensor})[0]
            for (index,_),scores in zip(batch,predictions):
                if text:=self.decode(scores):
                    if index==2:
                        text = re.sub(r'^[蛊盘金盗]司(?=\s*[×xX]?\s*\d)','盎司',text)
                        text = re.sub(r'^反应金晶体(?=\s*[×xX]?\s*\d)','反应釜晶体',text)
                    if index==3:
                        text = text.replace('开启定箱','开启宝箱')
                    result[index].append(text)
        return result
