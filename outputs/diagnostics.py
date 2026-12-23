"""本机识别诊断。只写固定的判断原因和点位编号，不保存读屏内容。"""
from collections import Counter
import re
import time
from pathlib import Path
from atlas_data import INFO


class RecognitionLog:
    LIMIT = 256 * 1024

    def __init__(self, path: Path):
        self.path = path
        self.recent = {}
        self.counts = Counter()

    def summary(self) -> str:
        if not self.counts:
            return ''
        reason,count = self.counts.most_common(1)[0]
        return f'本次常见提示 ×{count}  {reason}'

    def __call__(self, reason: str, *ids: int) -> None:
        now = time.monotonic()
        key = reason,ids
        if 0 <= now-self.recent.get(key, -10) < 5:
            return
        if len(self.recent) >= 96:
            self.recent.clear()
        self.recent[key] = now
        if reason.startswith(('未记：','丢弃：','等待：')):
            self.counts[reason] += 1
        codes = []
        for n in ids:
            code = str(INFO.get(n, {}).get('id', n))
            codes.append(code if re.fullmatch(r'[A-Z]{2}\d{4,8}', code) else str(n))
        stamp = time.strftime('%Y-%m-%d %H:%M:%S')
        line = f"{stamp}  {','.join(codes) or '-'}  {reason}\n"
        try:
            if self.path.exists() and self.path.stat().st_size + len(line.encode('utf8')) > self.LIMIT:
                self.path.replace(self.path.with_suffix('.log.1'))
            with self.path.open('a', encoding='utf8', newline='\n') as out:
                out.write(line)
        except OSError:
            # 文件被占用或目录只读时，不能中断定位和进度保存。
            return
