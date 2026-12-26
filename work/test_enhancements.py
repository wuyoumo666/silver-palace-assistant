"""验证 OCR 帧差缓存/EcoQoS/预热、HDR 过曝补偿、筛选持久化与预设、自动滚动备份、诊断导出与机关连线。"""
import json
import math
import sys
import time
from pathlib import Path
from unittest.mock import Mock, patch
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, 'outputs')
from capture import hdr_enabled
from locator import Fix, Locator, compass, normalize_frame
from task_reader import Reader, RegionCache, disable_power_throttling
from preview_ui import create
from test_bar import click, labels


def test_ocr_cache_and_ecoqos():
    assert isinstance(disable_power_throttling(), bool)
    cache = RegionCache()
    base = [Image.new('L', size, 45) for size in ((528, 360), (760, 380), (340, 474), (325, 218))]
    skip, thumbs = cache.check(base, 10.0)
    assert skip == set()
    merged = cache.merge(base, [['任务A'], [], [], []], skip, thumbs, 10.0)
    assert merged == [['任务A'], [], [], []]

    # 画面未变化，应全部跳过并复用缓存。
    skip2, thumbs2 = cache.check(base, 10.3)
    assert skip2 == {0, 1, 2, 3}
    merged2 = cache.merge(base, [[], [], [], []], skip2, thumbs2, 10.3)
    assert merged2 == [['任务A'], [], [], []]

    # 右侧奖励栏出现一行极小文字，必须立刻打破缓存，绝不漏记。
    changed = [im.copy() for im in base]
    draw = ImageDraw.Draw(changed[2])
    draw.text((24, 180), '盎司 ×500', fill=245, font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 24))
    skip3, thumbs3 = cache.check(changed, 10.5)
    assert 2 not in skip3 and {0, 1, 3} <= skip3
    merged3 = cache.merge(changed, [[], [], ['盎司 ×500'], []], skip3, thumbs3, 10.5)
    assert merged3 == [['任务A'], [], ['盎司 ×500'], []]

    # 超过 2 秒刷新窗口后强制重扫。
    skip4, _ = cache.check(changed, 12.6)
    assert skip4 == set()

    # 真实 ONNX 引擎测试预热 + 连续同帧跳过。
    rd = Reader('ONNX')
    try:
        end = time.monotonic() + 10
        while rd.busy and not rd.failed and time.monotonic() < end:
            time.sleep(.01)
        assert not rd.failed and rd.engine == 'ONNX'
        rd.submit(changed, 1)
        r1, m1 = rd.results.get(timeout=8)
        assert m1 == 1 and '盎司' in ''.join(r1[2])
        t0 = time.monotonic()
        rd.submit(changed, 2)
        r2, m2 = rd.results.get(timeout=8)
        dt_ms = (time.monotonic() - t0) * 1000
        assert m2 == 2 and r2 == r1
        assert rd.stats['frames'] == 2 and rd.stats['skipped'] >= 4 and dt_ms < 120, (rd.stats, dt_ms)
        rd.clear_cache()
        rd.submit(changed, 3)
        r3, m3 = rd.results.get(timeout=8)
        assert m3 == 3 and r3 == r1 and rd.stats['skipped'] == 4, rd.stats
    finally:
        rd.close()
    print('PASS OCR RegionCache, small reward delta detection, EcoQoS call and ONNX warmup/cache')


def test_hdr_and_overexposure(city):
    status = hdr_enabled()
    assert status in (True, False, None)
    loc = Locator(city)
    src = Image.open('work/live.png').convert('L')
    # 构造模拟 HDR 过曝发白图（挤在 208..255 之间），并故意在边角放一颗暗点，验证不会漏拉伸。
    over = src.point(lambda v: min(255, round(208 + v * 0.185)))
    over.putpixel((0, 0), 12)
    norm = normalize_frame(over)
    assert norm is not over
    low, high = norm.getextrema()
    assert high - low > 180
    loc.last = None
    fix = loc.locate(over)
    assert fix and math.dist((fix.x, fix.y), (2081, 490)) < 3, fix
    # 纯白图仍应被拒绝。
    assert loc.locate(Image.new('L', (192, 192), 252)) is None
    assert compass(Image.new('L', (192, 192), 252)) is None
    print('PASS HDR DisplayConfig query and overexposed minimap stretch recovery, hdr =', status)


def test_filters_backups_diagnosis_and_links():
    r, g, tmp = create()
    try:
        # 1) 筛选预设与持久化
        r.ui.expanded = True
        r.render()
        click(r, 326, 98)
        assert r.ui.page == '筛选'
        assert {'寻宝', '采集', '任务'} <= set(labels(r))
        click(r, 305, 92)  # 点「采集」预设
        click(r, 477, 537)  # 点「应用筛选」
        assert r.filter_path.is_file()
        saved_filters = json.loads(r.filter_path.read_text('utf8'))
        assert '槲寄生' in saved_filters and '基础' not in saved_filters
        assert not r.pad.path.exists()

        # 2) 自动滚动备份（最多保留 10 份）
        r.save([101])
        assert not r.backup_dir.exists()
        r.save([101, 102, 103])  # 批量新增触发强制备份
        assert len(list(r.backup_dir.glob('progress_*.json'))) == 1
        assert json.loads(next(r.backup_dir.glob('progress_*.json')).read_text('utf8')) == [101]
        for i in range(12):
            r.save([101, 102, 103 + i, 200 + i])
        backups = sorted(r.backup_dir.glob('progress_*.json'))
        assert len(backups) == 10, len(backups)

        # 3) 记录与恢复页导出脱敏诊断摘要
        r.diagnostics('未记：测试诊断原因', 101)
        r.ui.records('自动')
        r.render()
        assert '导出诊断摘要' in labels(r)
        with patch.object(g['messagebox'], 'showinfo') as info_box:
            click(r, 420, 550)
            info_box.assert_called_once()
        diag_path = g['SAVE'].with_name('diagnosis_summary.txt')
        assert diag_path.is_file()
        diag_text = diag_path.read_text('utf8')
        assert '脱敏诊断摘要' in diag_text and 'Windows HDR' in diag_text and '自动备份 10 份' in diag_text
        assert '未记：测试诊断原因' in diag_text

        # 4) 机关与精工箱连线绘制
        mech, box = next((m, b) for m, b in r.plan.rewards.items() if not r.plan.spots[b].underground)
        r.ui.page = ''
        r.plan.selected = set(r.plan.categories)
        spot = r.plan.spots[box]
        r.manual(Fix(round(spot.x) - 10, round(spot.y) - 10, 0, .9))
        r.choose(box)
        r.render()
        purple_lines = [item for item in r.cv.find_all()
                        if r.cv.type(item) == 'line' and r.cv.itemcget(item, 'fill') == '#e4abff']
        assert len(purple_lines) >= 1
        g['capture'].assert_not_called()

        # 5) 销毁后用同一临时目录新开一个 Radar，验证重启后自动恢复筛选。
        r.root.destroy()
        Radar = g['Radar']
        root2 = g['tk'].Tk()
        root2.withdraw()
        try:
            r2 = Radar(root2)
            assert r2.plan.selected == set(saved_filters)
        finally:
            root2.destroy()
    finally:
        try:
            r.root.destroy()
        except Exception:
            pass
        tmp.cleanup()
    print('PASS filter presets & persistence, rolling 10 backups, diagnosis export and puzzle pair link')


def test_empty_chest_detection_improvements():
    from dataclasses import replace
    from atlas_data import BY_ID
    from test_close_chests import scene
    box = BY_ID['FC0406']
    r, g, tmp = create()
    try:
        r.ui.chests()
        r.live = True
        r.status = '已定位'
        spot = r.plan.spots[box]
        # 1) 昼夜整体亮度偏移（-14 / +14）下：空地仍识别为 clear，有箱子图标绝不误判。
        pose = Fix(round(spot.x) - 14, round(spot.y), 0, .76)
        dx, dy = spot.x - pose.x, spot.y - pose.y
        for shift in (-14, 14):
            empty_im = scene(pose).point(lambda v, s=shift: max(0, min(255, v + s)))
            full_im = scene(pose, icon=box).point(lambda v, s=shift: max(0, min(255, v + s)))
            assert r.observer.classify(empty_im, pose, dx, dy) == 'clear', shift
            assert r.observer.classify(full_im, pose, dx, dy) == 'box', shift

        # 2) 10~13 单位近距离直冲空箱：仍能安全排除中央箭头并触发路过延后。
        rush = [Fix(round(spot.x) - d, round(spot.y), 0, .76) for d in (15, 14, 12, 11)]
        with patch('time.monotonic', return_value=30.) as clock:
            for f in rush:
                clock.return_value += .16
                r.fix = f
                r.observe(scene(f))
        assert r.deferred == {box}
        r.clear_deferred()
        r.reset_scan()

        # 3) 走过来攒了 3 个路过坐标后在 11 单位处停稳 1.2 秒看空地，应顺利触发疑似已开。
        stop_pose = Fix(round(spot.x) - 11, round(spot.y), 0, .76)
        approach = [Fix(round(spot.x) - d, round(spot.y), 0, .76) for d in (15, 14, 12)]
        with patch('time.monotonic', return_value=50.) as clock, \
                patch.dict(g, chest_scene=lambda *_: Image.new('RGB', (262, 185))):
            for f in approach:
                clock.return_value += .15
                r.fix = f
                r.observe(scene(f), focus=42)
            assert not r.deferred and not r.inferred
            for i in range(9):
                clock.return_value += .18
                r.fix = replace(stop_pose, angle=i % 2)
                r.observe(scene(r.fix), focus=42)
        assert box in r.inferred and not r.done

        # 4) 邻箱已收集/已消后应解除误锁，且当前筛选内非首站路过应给出轻提示。
        r.save([], True)
        r.clear_deferred()
        r.reset_scan()
        target = BY_ID['BC0512']
        n1, n2 = BY_ID['BC0511'], BY_ID['FC0507']
        tspot = r.plan.spots[target]
        pass_path = [Fix(round(tspot.x) - d, round(tspot.y), 0, .76) for d in (16, 15, 13, 12)]
        with patch('time.monotonic', return_value=80.) as clock:
            for f in pass_path:
                clock.return_value += .16
                r.fix = f
                r.observe(scene(f))
        assert target not in r.deferred  # 邻箱未收时保持保护
        r.save([n2])
        r.save([n1], True)
        r.reset_scan()
        r.plan.route = [box]  # 让 target 成为非首站但在当前筛选中
        with patch('time.monotonic', return_value=100.) as clock:
            for f in pass_path:
                clock.return_value += .16
                r.fix = f
                r.observe(scene(f))
        assert target in r.deferred and r.notice == '顺路跳过空位 BC0512', (r.deferred, r.notice)
        g['capture'].assert_not_called()
    finally:
        r.root.destroy()
        tmp.cleanup()
    print('PASS lighting bias tolerance, 10-13 close pass defer, walk-then-stop inferred and unlocked neighbor notice')


def test_ocr_noise():
    from offline_ocr import OfflineOCR
    from test_task_reader import sample
    reader = OfflineOCR.__new__(OfflineOCR)
    reader.detect = Mock(return_value=[])
    noisy = Image.new('L',(340,474),45)
    for i in range(8):
        noisy.putpixel((20*i,50),254)
    faint = Image.new('L',(528,360),168)
    faint.putpixel((2,2),169)
    assert reader.recognize([noisy,faint,Image.new('L',(340,474),250)])==[[],[],[]]
    reader.detect.assert_not_called()
    tiny = sample((340,474),['×1'])
    reader.recognize([noisy,tiny,tiny],skip={1})
    regions = reader.detect.call_args.args[0]
    assert regions[:2]==[None,None] and regions[2] is not None
    print('PASS near-blank and noise skip inference, short reward still reaches detector')


def test_idle_and_profile():
    from task_tracker import Recall
    from atlas_data import BY_ID
    r,g,tmp = create()
    try:
        r.live = True
        n = BY_ID['MB0702']
        reader = r.reader = Mock(failed=False)
        r.reader_until = 220.
        r.tracker.suppressed.add(n)
        item = r.tracker.recent = Recall(BY_ID['FC0406'],210.,True)
        with patch.dict(g,capture=lambda:None),patch.object(r,'render'),patch('time.monotonic') as clock:
            for moment in (215.,221.):
                clock.return_value = moment
                r.tick()
                r.root.after_cancel(r.tick_job)
                r.tick_job = None
                assert bool(r.reader)==(moment<220.)
                assert r.tracker.recent is item and r.tracker.suppressed=={n}
        reader.close.assert_called_once()
        r.tracker.feed([[],[],[]],None,False,222.,set())
        assert r.tracker.suppressed=={n} and r.tracker.recall(226.,[]) is None
        main = r.profiles.active
        r.book.log.phase = 3
        r.book.log.steps = {'ER0801':2}
        r.book.log.save()
        r.extra_path.write_text(json.dumps(['local-A','MB0702']),'utf8')
        r.create_profile('回放小号')
        assert not r.book.log.steps and not r.extra and r.book.log.phase==-1
        assert not r.tracker.suppressed and not r.tracker.recent
        r.extra_path.write_text(json.dumps(['local-B']),'utf8')
        r.switch_profile(main)
        assert r.book.log.phase==3 and r.book.log.steps=={'ER0801':2}
        assert r.extra=={'local-A'} and n in r.done and r.legacy_quests
        r.switch_profile('回放小号')
        assert r.extra=={'local-B'} and not r.done and not r.legacy_quests
        r.tracker.suppressed.add(n)
        r.manual(None)
        assert not r.tracker.suppressed
        print('PASS reader idle stop preserves undo and timed recall, profile quest steps and legacy extras isolated')
    finally:
        r.root.destroy()
        tmp.cleanup()


if __name__ == '__main__':
    test_ocr_noise()
    test_idle_and_profile()
    test_ocr_cache_and_ecoqos()
    r, _, tmp = create()
    try:
        test_hdr_and_overexposure(r.city)
    finally:
        r.root.destroy()
        tmp.cleanup()
    test_filters_backups_diagnosis_and_links()
    test_empty_chest_detection_improvements()
