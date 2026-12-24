"""仅在缺少微软雅黑时，为当前进程加载发行包内的中文字体。"""
import ctypes
from pathlib import Path
import os

FALLBACK = Path(__file__).resolve().parent/'font'/'SourceHanSansCN-Regular.otf'
FAMILY = 'Microsoft YaHei UI'
if not (Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'msyh.ttc').exists() and FALLBACK.exists():
    if ctypes.windll.gdi32.AddFontResourceExW(str(FALLBACK),0x10,None):
        FAMILY = 'Source Han Sans CN'
