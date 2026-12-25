"""本机识别诊断。只写固定的判断原因和点位编号，不保存读屏内容。"""
from collections import Counter
import platform
import re
import sys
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

    def tail(self, limit: int = 30) -> list[str]:
        try:
            if not self.path.is_file():
                return []
            lines = self.path.read_text('utf8', errors='replace').splitlines()
            return lines[-limit:]
        except OSError:
            return []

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


def build_diagnosis(info: dict) -> str:
    """生成不含截图、隐私路径或读屏原文的脱敏环境自检与诊断摘要。"""
    hdr = info.get('hdr')
    hdr_text = '开启（若小地图发白建议临时关闭）' if hdr is True else '关闭' if hdr is False else '未知'
    ocr_stats = info.get('ocr_stats') or {}
    frames = ocr_stats.get('frames', 0)
    regions = ocr_stats.get('regions', 0)
    skipped = ocr_stats.get('skipped', 0)
    avg_ms = (ocr_stats.get('ms_total', 0.0) / frames) if frames else 0.0
    skip_pct = (skipped * 100.0 / regions) if regions else 0.0
    checks = []
    if hdr is True:
        checks.append('检测到 Windows HDR 已开启，如遇小地图过曝可临时关闭对比')
    if info.get('ocr_failed'):
        checks.append('Windows 与内置 OCR 均不可用，请检查发行包是否完整解压')
    if info.get('bad_frame'):
        checks.append('最近出现画面异常：' + info['bad_frame'])
    if not checks:
        checks.append('未发现明显环境异常')
    lines = [
        '=== 白银之城 · 寻宝雷达 脱敏诊断摘要 ===',
        f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"运行环境：{info.get('mode', '源码')}  |  Python {sys.version.split()[0]}  |  {platform.platform()}",
        f"屏幕尺寸：{info.get('screen', '未知')}  |  Windows HDR：{hdr_text}",
        f"地图来源：{info.get('map_source', '未知')}  |  点位总数：{info.get('total_spots', 0)}  |  图像模板：{'有' if info.get('has_templates') else '无'}",
        f"文字识别：偏好 {info.get('ocr_preferred', 'Windows')}  |  当前 {info.get('ocr_engine') or '未启动'}  |  均值 {avg_ms:.0f}ms（帧差跳过 {skip_pct:.0f}%，共 {frames} 帧）",
        f"进度统计：已确认 {info.get('done', 0)}  |  疑似 {info.get('inferred', 0)}  |  延后 {info.get('deferred', 0)}  |  自动备份 {info.get('backups', 0)} 份",
        '环境自检：' + '；'.join(checks),
    ]
    recent = info.get('recent_logs') or []
    lines.append('')
    lines.append(f'--- 最近脱敏识别记录（最多 {len(recent)} 条）---')
    lines.extend(recent if recent else ['（暂无记录）'])
    return '\n'.join(lines) + '\n'


def export_diagnosis(path: Path, text: str) -> Path:
    tmp = path.with_suffix('.tmp')
    tmp.write_text(text, 'utf8', newline='\n')
    tmp.replace(path)
    return path
