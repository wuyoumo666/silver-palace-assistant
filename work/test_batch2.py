"""第二批功能 + 新版 Apple 毛玻璃前端本地服务回归测试。"""
import io
import json
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'outputs'))
sys.path.insert(0, str(ROOT / 'work'))

from PIL import Image
from atlas_data import picture_path
from extras import (
    APP_VERSION,
    ProfileStore,
    RespawnStore,
    check_update,
    decode_share_code,
    encode_share_code,
    parse_version,
)
from explore import MATERIALS
from locator import Fix, Locator
from preview_ui import create
from quests import QUESTS
from web_panel import WebPanel, _map_jpeg_bytes, build_map_data


def test_respawn_store():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / 'respawn.json'
        store = RespawnStore(p)
        assert not p.exists()
        t0 = 1_700_000_000.0
        due = store.mark(-101, '槲寄生', ttl=120, now=t0)
        assert due == t0 + 120 and p.is_file()
        assert -101 in store.hidden_ids(now=t0 + 60)
        # 到期后自动清理恢复
        assert store.hidden_ids(now=t0 + 121) == set()
        assert store.entries(now=t0 + 121) == []
        # 手动重置
        store.mark(-202, '液银', ttl=3600, now=t0)
        assert store.reset(-202) is True
        assert store.reset(-202) is False
        assert store.hidden_ids(now=t0 + 10) == set()
    print('PASS respawn_store')


def test_profile_store():
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        ps = ProfileStore(base)
        assert not (base / 'profiles').exists()
        (base / 'progress.json').write_text('[1, 2, 3]', 'utf8')
        (base / 'quest_state.json').write_text('{"phase": 3, "rep": 2, "steps": {"Q1": 1}}', 'utf8')
        (base / 'gucia_extra.json').write_text('["EX0101"]', 'utf8')
        assert ps.list_profiles()[0]['done'] == 3

        ps.create('小号', '测试小号')
        ps.switch('小号')
        assert ps.active == '小号'
        assert not (base / 'progress.json').exists()
        assert not (base / 'quest_state.json').exists()
        assert not (base / 'gucia_extra.json').exists()
        (base / 'progress.json').write_text('[99]', 'utf8')
        (base / 'quest_state.json').write_text('{"phase": 0}', 'utf8')

        ps.switch('主号')
        assert json.loads((base / 'progress.json').read_text('utf8')) == [1, 2, 3]
        assert json.loads((base / 'quest_state.json').read_text('utf8'))['phase'] == 3
        assert json.loads((base / 'gucia_extra.json').read_text('utf8')) == ['EX0101']
        ps.switch('小号')
        assert json.loads((base / 'progress.json').read_text('utf8')) == [99]
        assert json.loads((base / 'quest_state.json').read_text('utf8'))['phase'] == 0

        try:
            ps.create('../bad')
            raise AssertionError('should reject invalid profile name')
        except ValueError:
            pass
    print('PASS profile_store')


def test_share_code():
    code = encode_share_code(['基础', '精工', '槲寄生'], [10, 20, 30])
    assert code.startswith('SP1-')
    parsed = decode_share_code(code, {'基础', '精工'})
    assert parsed['selected'] == ['基础', '精工']
    assert parsed['route'] == [10, 20, 30]
    for bad in ('', 'BAD-123', 'SP1-not_valid_zlib!!!'):
        try:
            decode_share_code(bad)
            raise AssertionError(f'should fail for {bad!r}')
        except ValueError:
            pass
    print('PASS share_code')


def test_manual_update_check():
    assert parse_version('v0.3.1') > parse_version('0.3.0')

    class DummyResp:
        def __init__(self, payload):
            self._data = json.dumps(payload).encode('utf8')

        def read(self):
            return self._data

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    newer = check_update(
        '0.3.0',
        opener=lambda req, timeout=5: DummyResp({
            'tag_name': 'v0.3.1',
            'name': '修复更新',
            'html_url': 'https://github.com/wuyoumo666/silver-palace-assistant/releases/tag/v0.3.1',
        }),
    )
    assert newer['ok'] and newer['has_update'] and newer['latest'] == '0.3.1'
    assert str(newer['mirror_url']).startswith('https://ghfast.top/')

    same = check_update(
        APP_VERSION,
        opener=lambda req, timeout=5: DummyResp({'tag_name': 'v' + APP_VERSION}),
    )
    assert same['ok'] and not same['has_update']

    def fail_open(req, timeout=5):
        raise urllib.error.URLError('offline')

    offline = check_update(APP_VERSION, opener=fail_open)
    assert not offline['ok'] and 'mirror_url' in offline and offline['error']
    print('PASS manual_update_check')


def test_locator_motion_predict():
    city = Image.new('L', (512, 512), 120)
    loc = Locator(city)
    t = 100.0
    loc.last = Fix(200, 200, 0, 0.7)
    loc.last_time = t - 0.1
    loc.velocity = (80.0, -40.0)
    pred = loc.predicted_center(now=t)
    assert pred is not None
    assert pred[0] > 200 and pred[1] < 200
    assert ((pred[0] - 200) ** 2 + (pred[1] - 200) ** 2) ** 0.5 <= 14.5

    # 关闭开关后不再预测
    loc.motion_predict = False
    assert loc.predicted_center(now=t) is None

    # 空白图像下不会凭预测编造假定位
    loc.motion_predict = True
    assert loc.track(Image.new('L', (192, 192), 120)) is None
    assert loc.velocity == (0.0, 0.0)
    print('PASS locator_motion_predict')


def test_offline_map():
    from unittest.mock import patch
    r, g, tmp = create()
    try:
        r.plan.selected = set(r.plan.categories)
        for under in (False, True):
            data = build_map_data(r, under)
            for p in data['points']:
                key = p['code_id']
                assert p['has_photo'] == bool(key and picture_path(key).is_file()), key
            with patch.object(Path, 'is_file', side_effect=AssertionError('重复逐点查盘')):
                assert build_map_data(r, under) == data

        chest, quest = r.points[0][0], next(iter(QUESTS))
        r.save([chest, quest])
        r.restore(quest)
        assert chest in r.done and quest not in r.done and quest not in r.keep
        r.restore(chest)
        assert not r.done and chest in r.keep
        assert 'observer' not in vars(r) and 'city' not in vars(r)

        # 导入版仅有 PNG，转码结果也应复用。
        base = Path(tmp.name)
        Image.new('RGBA', (42, 24), 'blue').save(base / 'city.png')
        jpg = _map_jpeg_bytes(base)
        with Image.open(io.BytesIO(jpg)) as im:
            assert im.format == 'JPEG' and im.size == (42, 24)
        assert _map_jpeg_bytes(base) is jpg
        g['capture'].assert_not_called()
        print('PASS offline map photos, no repeated file probes, cached JPEG, lightweight undo')
    finally:
        r.root.destroy()
        tmp.cleanup()


def test_web_panel_api():
    import threading
    r, g, tmp = create()
    panel = WebPanel(r)
    try:
        panel.start()
        base = f'http://127.0.0.1:{panel.port}'
        local = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def call_with_pump(fn):
            done = threading.Event()
            box = {}

            def worker():
                try:
                    box['val'] = fn()
                except Exception as exc:
                    box['err'] = exc
                finally:
                    done.set()

            t = threading.Thread(target=worker, daemon=True)
            t.start()
            while not done.is_set():
                r.root.update()
                time.sleep(0.005)
            t.join(timeout=2)
            if 'err' in box:
                raise box['err']
            return box['val']

        # 1. 首页可打开且含新版金色主题变量
        html = local.open(base + '/', timeout=3).read().decode('utf8')
        assert '#c9a86a' in html and 'api/action' in html

        # 2. 未带 token 访问 API 必须被拦截
        try:
            local.open(base + '/api/state', timeout=3)
            raise AssertionError('expected 403 without token')
        except urllib.error.HTTPError as err:
            assert err.code == 403

        def req_json(path: str, body: dict | None = None):
            def _do():
                data = json.dumps(body).encode('utf8') if body is not None else None
                headers = {'X-Radar-Token': panel.token}
                if data is not None:
                    headers['Content-Type'] = 'application/json'
                req = urllib.request.Request(base + path, data=data, headers=headers)
                with local.open(req, timeout=4) as resp:
                    return json.loads(resp.read().decode('utf8'))
            return call_with_pump(_do)

        st = req_json('/api/state')
        assert st['ok'] and st['state']['version'] == APP_VERSION
        assert st['state']['active_profile'] == '主号'

        # 预设 + 分享码往返
        res = req_json('/api/action', {'action': 'apply_preset', 'payload': {'preset': '采集'}})
        assert res['ok'] and set(res['state']['selected']).issubset(set(MATERIALS))
        exported = req_json('/api/action', {'action': 'export_share', 'payload': {}})
        code = exported['code']
        assert code.startswith('SP1-')

        req_json('/api/action', {'action': 'apply_preset', 'payload': {'preset': '寻宝'}})
        imported = req_json('/api/action', {'action': 'import_share', 'payload': {'code': code}})
        assert set(imported['state']['selected']).issubset(set(MATERIALS))

        # 采集物冷却标记 + 重置（不碰 progress.json）
        mat_id = next(sid for sid, sp in r.plan.spots.items() if sp.category in MATERIALS)
        r_mark = req_json('/api/action', {'action': 'mark_respawn', 'payload': {'id': mat_id, 'ttl': 600}})
        assert r_mark['ok'] and mat_id in r.respawns.hidden_ids()
        assert not g['SAVE'].exists()
        req_json('/api/action', {'action': 'reset_respawn', 'payload': {'id': mat_id}})
        assert mat_id not in r.respawns.hidden_ids()

        # 多存档新建与切换
        r.save([1, 2])
        req_json('/api/action', {'action': 'create_profile', 'payload': {'name': '测试小号', 'note': '回归'}})
        assert r.profiles.active == '测试小号' and r.done == []
        req_json('/api/action', {'action': 'switch_profile', 'payload': {'name': '主号'}})
        assert r.profiles.active == '主号' and r.done == [1, 2]

        # 设置同步：主题、防抖、OCR、新手指引、脱敏诊断导出
        req_json('/api/action', {'action': 'set_theme', 'payload': {'theme': 'light'}})
        assert r.pad.theme == 'light'
        req_json('/api/action', {'action': 'set_motion_predict', 'payload': {'enabled': False}})
        assert r.pad.motion_predict is False
        req_json('/api/action', {'action': 'set_ocr', 'payload': {'engine': 'ONNX'}})
        assert r.pad.ocr == 'ONNX'
        req_json('/api/action', {'action': 'finish_guide', 'payload': {}})
        assert r.pad.guide_done is True
        # 新增的 6 项设置联动
        s1 = req_json('/api/action', {'action': 'set_route_enabled', 'payload': {'enabled': False}})
        assert s1['state']['route_enabled'] is False and r.plan.enabled is False
        s2 = req_json('/api/action', {'action': 'set_prefer_precious', 'payload': {'enabled': True}})
        assert s2['state']['prefer_precious'] is True and r.plan.prefer is True
        s3 = req_json('/api/action', {'action': 'toggle_region', 'payload': {'enabled': False}})
        assert s3['state']['region_enabled'] is False and r.pad.region is False
        s4 = req_json('/api/action', {'action': 'toggle_chests', 'payload': {'enabled': False}})
        assert s4['state']['chests_enabled'] is False and r.pad.chests is False
        req_json('/api/action', {'action': 'toggle_chests', 'payload': {'enabled': True}})
        s5 = req_json('/api/action', {'action': 'toggle_gamepad', 'payload': {'enabled': False}})
        assert s5['state']['gamepad_enabled'] is False and r.pad.enabled is False
        s6 = req_json('/api/action', {'action': 'set_island_position', 'payload': {'position': 'left'}})
        assert s6['state']['island_position'] == 'left' and r.pad.position == 'left'
        s7 = req_json('/api/action', {'action': 'set_island_position', 'payload': {'position': 'default'}})
        assert s7['state']['island_position'] == 'default' and r.pad.position is None
        assert '顶部居中' in s7['message']
        # 新增灵动岛前端设置：鼠标穿透、缩放、透明度、桌面真机试弹
        s8 = req_json('/api/action', {'action': 'set_hud_lock', 'payload': {'enabled': True}})
        assert s8['state']['hud_lock'] is True and r.pad.hud_lock is True
        s9 = req_json('/api/action', {'action': 'set_hud_scale', 'payload': {'scale': 1.25}})
        assert s9['state']['hud_scale'] == 1.25 and r.pad.hud_scale == 1.25
        s10 = req_json('/api/action', {'action': 'set_hud_alpha', 'payload': {'alpha': 0.75}})
        assert s10['state']['hud_alpha'] == 0.75 and r.pad.hud_alpha == 0.75
        req_json('/api/action', {'action': 'set_hud_lock', 'payload': {'enabled': False}})
        req_json('/api/action', {'action': 'set_hud_scale', 'payload': {'scale': 1.0}})
        req_json('/api/action', {'action': 'set_hud_alpha', 'payload': {'alpha': 1.0}})
        from unittest.mock import patch
        with patch.object(r.guide, 'preview_desktop') as mock_prev:
            pv = req_json('/api/action', {'action': 'preview_island', 'payload': {}})
            assert pv['ok']
            mock_prev.assert_called_once()
        # 模态弹窗类操作异步派发，不卡 6s 超时
        with patch.object(r, 'transfer') as mock_transfer:
            imp = req_json('/api/action', {'action': 'import_progress', 'payload': {}})
            assert imp['ok'] and imp.get('pending') is True
            r.root.update()
            mock_transfer.assert_called_once_with(True)
        assert isinstance(panel.window_pid(), int)
        diag = req_json('/api/action', {'action': 'export_diagnosis', 'payload': {}})
        assert diag['ok'] and '白银之城 · 寻宝雷达' in diag['text']

        # 大地图接口：底图、点位（含 is_material/pair_links/quest_zones）、设起点、选中与标记收集、切层
        with patch.object(panel, '_run_on_main', side_effect=AssertionError('底图不应阻塞主线程')):
            jpg_bytes = call_with_pump(lambda: local.open(f'{base}/api/map.jpg?token={panel.token}', timeout=4).read())
        assert jpg_bytes[:2] == b'\xff\xd8'
        mdata = req_json('/api/map-data?under=0')
        assert mdata['ok'] and len(mdata['map']['points']) > 0
        assert 'pair_links' in mdata['map'] and 'quest_zones' in mdata['map']
        assert 'is_material' in mdata['map']['points'][0]
        with patch.object(panel, '_run_on_main', wraps=panel._run_on_main) as main:
            req_json('/api/action', {'action': 'set_origin', 'payload': {'x': 1200, 'y': 1000}})
            main.assert_called_once()
        assert r.fix and r.fix.x == 1200 and r.fix.y == 1000
        first_pt = mdata['map']['points'][0]['id']
        req_json('/api/action', {'action': 'choose_spot', 'payload': {'id': first_pt}})
        assert r.plan.pinned == first_pt
        req_json('/api/action', {'action': 'toggle_spot_done', 'payload': {'id': first_pt}})
        assert first_pt in r.done
        req_json('/api/action', {'action': 'toggle_spot_done', 'payload': {'id': first_pt, 'done': True}})
        assert first_pt in r.done and sum(row[0] == first_pt for row in r.history) == 1
        req_json('/api/action', {'action': 'toggle_spot_done', 'payload': {'id': first_pt}})
        assert first_pt not in r.done
        req_json('/api/action', {'action': 'toggle_spot_done', 'payload': {'id': first_pt, 'done': False}})
        assert first_pt not in r.done
        req_json('/api/action', {'action': 'toggle_layer', 'payload': {'underground': True}})
        assert r.under is True

        # 任务簿接口：列表、步骤推进、主线进度、完成与恢复
        qdata = req_json('/api/quests')
        assert qdata['ok'] and len(qdata['quests']['items']) > 0
        qid = qdata['quests']['items'][0]['id']
        req_json('/api/action', {'action': 'quest_progress', 'payload': {'phase': 2}})
        assert r.book.log.phase == 2
        req_json('/api/action', {'action': 'quest_step', 'payload': {'id': qid, 'step': 1}})
        req_json('/api/action', {'action': 'quest_mark', 'payload': {'id': qid}})
        assert qid in r.done
        req_json('/api/action', {'action': 'quest_mark', 'payload': {'id': qid, 'done': True}})
        assert qid in r.done and sum(row[0] == qid for row in r.history) == 1
        req_json('/api/action', {'action': 'quest_mark', 'payload': {'id': qid}})
        assert qid not in r.done
        req_json('/api/action', {'action': 'quest_mark', 'payload': {'id': qid, 'done': False}})
        assert qid not in r.done

        # 可视化改键：键盘与鼠标录入 + 恢复默认
        req_json('/api/action', {'action': 'bind_key', 'payload': {'kind': '鼠标', 'action': 'menu', 'code': 5}})
        assert r.pad.bindings['鼠标']['menu'] == 5
        req_json('/api/action', {'action': 'bind_key', 'payload': {'kind': '键盘', 'action': 'mark', 'code': 0x100 | ord('K')}})
        assert r.pad.bindings['键盘']['mark'] == (0x100 | ord('K'))
        req_json('/api/action', {'action': 'reset_keys', 'payload': {}})
        assert r.pad.bindings['鼠标']['menu'] == 0 and r.pad.bindings['键盘']['menu'] == 119

        # 验证 stop() 唤醒挂起队列且绝不死锁
        pending_done = threading.Event()
        pending_box = {}
        panel._queue.put((lambda: None, pending_done, pending_box))
        t_stop = time.perf_counter()
        panel.stop()
        assert pending_done.is_set() and 'error' in pending_box
        assert time.perf_counter() - t_stop < 2.0

        print('PASS web_panel_api (full unified map, quests, rebinding, non-blocking dialogs, safe stop)')
    finally:
        panel.stop()
        r.root.destroy()
        tmp.cleanup()


def test_ingame_mouse_actions():
    import ctypes as ct
    import struct
    from unittest.mock import Mock, patch
    import win32gui as gui
    import hotkeys as h
    from gamepad import Controls

    def packet(flags: int):
        def read(handle, command, data, size, header):
            struct.pack_into('H', data, header + 4, flags)
            return header + 24
        return read

    with tempfile.TemporaryDirectory() as td:
        r = Mock()
        r.pad = Controls(Path(td) / 'controls.json')
        r.pad.bindings['键盘'] = dict.fromkeys(r.pad.bindings['键盘'], 0)
        r.pad.bind_key('鼠标', 'menu', 5)
        r.pad.bind_key('鼠标', 'map', 6)
        r.pad.bind_key('鼠标', 'skip', 4)
        r.play.hwnd = 42
        r.play.panel.return_value = 99
        r.play.targets.return_value = (1, None)
        k = h.Hotkeys(r)
        held = set()
        try:
            with patch.object(gui, 'GetForegroundWindow', return_value=42), \
                    patch.object(h, 'down', side_effect=held.__contains__), \
                    patch.object(h.time, 'monotonic', return_value=10.0) as now:
                def raw_tap(flags: int):
                    with patch.object(ct.windll.user32, 'GetRawInputData', side_effect=packet(flags)), \
                            patch.object(ct.windll.user32, 'GetMessageTime', return_value=1000), \
                            patch.object(h.win32api, 'GetTickCount', return_value=1000):
                        gui.SendMessage(k.window, 0xff, 1, 0)

                k.poll(True, False)
                assert k.raw and 4 in k.mouse_extra and 6 in k.mouse_extra
                # 1. 短按侧键前进（map）在两次轮询间隙完成，也能被 Raw Input 捕获
                raw_tap(0x100)
                k.poll(True, False)
                assert r.play.execute.call_args.args[0] == 'map'
                # 2. 按住 Shift 冲刺时短按鼠标中键（skip），依然能生效
                now.return_value += 0.2
                held.add(16)
                raw_tap(0x10)
                k.poll(True, False)
                assert r.play.execute.call_args.args[0] == 'skip'
                # 3. 轮询回退路径：按住 Shift + 侧键前进同样放行，且随后到达的同键延迟 Raw Input 不重复一开一关
                held.clear()
                k.poll(True, False)
                now.return_value += 0.3
                calls_before = r.play.execute.call_count
                held.update((16, 6))
                k.poll(True, False)
                assert r.play.execute.call_count == calls_before + 1 and r.play.execute.call_args.args[0] == 'map'
                now.return_value += 0.02
                raw_tap(0x100)
                k.poll(True, False)
                assert r.play.execute.call_count == calls_before + 1
                print('PASS ingame_mouse_actions (middle/forward raw tap + Shift sprint + anti-double-toggle)')
        finally:
            k.close()


def test_spring_island():
    from unittest.mock import patch
    from guide import Spring, compose, _header_shell
    from island import Island, header_mood, photo
    from PIL import Image

    # 1. 二阶弹簧展开存在柔和微过冲，且可在半途打断平滑折返
    sp = Spring(0.0, stiffness=420.0, damping=27.5, eps=0.005, v_eps=0.05)
    sp.set(1.0)
    peak = 0.0
    for _ in range(45):
        v = sp.step(0.012)
        peak = max(peak, v)
    assert peak > 1.02 and sp.settled and sp.value == 1.0, (peak, sp.value)

    # 半途打断：从 0 推向 1 的中途改目标为 0，应无缝保留惯性后折返
    sp2 = Spring(0.0, stiffness=420.0, damping=27.5)
    sp2.set(1.0)
    for _ in range(5):
        sp2.step(0.012)
    mid_v = sp2.velocity
    assert mid_v > 0
    sp2.set(0.0, stiffness=540.0, damping=42.0)
    assert sp2.velocity == mid_v  # 动量未清零
    for _ in range(50):
        sp2.step(0.012)
    assert sp2.settled and sp2.value == 0.0

    # 2. 情绪判定与带脉冲/宽度变形 + 分离式徽章/文字层（左锚定不漂移）的 2x 九宫格液态合成
    assert header_mood('已自动记录 · 精工宝箱', 10, 10) == 'ok'
    assert header_mood('旧港区 · 精工宝箱', 0.5, 0.5) == 'near'
    assert header_mood('密码箱 1234', 15, 10) == 'code'
    ui = Island(1.0)
    head = ui.header('已记录 · 精工宝箱   +1', 0, 0)
    prev = ui.header('旧港区 · 精工宝箱   约 36 米', 20, -30)
    badge, text_im, _, kind = ui.header_parts('已记录 · 精工宝箱   +1', 0, 0)
    prev_badge, prev_text, _, _ = ui.header_parts('旧港区 · 精工宝箱   约 36 米', 20, -30)
    assert kind == 'ok' and text_im is not None and prev_text is not None
    morphed = compose(head, None, 0.0, False, width_override=head.width + 20, pulse=0.04,
                      mood='ok', prev_head=prev, head_fade=0.5,
                      badge=badge, text_layer=text_im, prev_text=prev_text, centered_head=False)
    assert morphed.mode == 'RGBA' and morphed.width > head.width + 20

    # 连续转向时不能把上一帧的箭头或进度环画进底图。
    _header_shell.cache_clear()
    first = compose(prev, None, 0., False, badge=prev_badge, text_layer=prev_text).tobytes()
    turned = ui.header_parts('旧港区 · 精工宝箱   约 36 米', -20, 30)[0]
    assert compose(prev, None, 0., False, badge=turned, text_layer=prev_text, hold_frac=.5).tobytes() != first
    assert compose(prev, None, 0., False, badge=prev_badge, text_layer=prev_text).tobytes() == first
    assert _header_shell.cache_info().hits == 2
    assert compose(prev, None, 0., False, badge=prev_badge, text_layer=prev_text, bg_alpha=.55).tobytes() != first
    assert _header_shell.cache_info().currsize == 1

    # 3. 竖屏预览图（若本地存在 LC0303.webp）应被柔焦铺成横框而非细长竖条
    with tempfile.TemporaryDirectory() as td:
        tall_path = Path(td) / 'TALL.webp'
        Image.new('RGB', (400, 900), (140, 110, 80)).save(tall_path)
        photo.cache_clear()
        with patch('island.picture_path', return_value=tall_path):
            framed = photo('TALL', 300, 168)
        assert framed is not None and framed.size == (300, 168)

    # 4. 新增灵动岛前端体验优化：紧凑高度角标、长文案 2 行折行、长按进度环、倒计时细线、贴底向上展开
    from island import compact_elevation, hold_ring
    from docking import place
    assert compact_elevation('高约6米') == '↑6m'
    assert compact_elevation('低约4米') == '↓4m'
    assert compact_elevation('大致同高') == ''

    wrapped = ui.wrap_lines('找到电网附近的电激核心并搬起投放到高台角落空底座等待电网关闭后再开箱', 12.5, False, 260, 2)
    assert len(wrapped) == 2 and wrapped[0] and wrapped[1]

    ring = hold_ring(44, 25, emerald=True)
    assert ring.size == (44, 44) and ring.getchannel('A').getbbox() is not None
    # 仅箭头模式长按也能叠画进度环
    plain_head = ui.header('', 15, -20)
    plain_ring = compose(plain_head, None, 0.0, True, hold_frac=0.6, hold_emerald=True)
    assert plain_ring.tobytes() != plain_head.tobytes()
    # 展开态带倒计时细线与长按进度环正常渲染；调低背景透明度时，示意图主体必须保持 100% 实色不透明
    opaque_body = Image.new('RGBA', (352, 160), (80, 120, 160, 255))
    with_bar = compose(head, opaque_body, 1.0, False, badge=badge, text_layer=text_im,
                       hold_frac=0.5, hold_emerald=False, peek_rem=0.5, bg_alpha=0.55)
    assert with_bar.height > head.height + 140
    # 壳体顶部空余区变通透，而展开示意图中心像素 Alpha 仍为 255 不变透明
    assert with_bar.getpixel((with_bar.width // 2, 4))[3] < 170
    assert with_bar.getpixel((with_bar.width // 2, head.height + 80))[3] == 255
    # 贴底位置展开应向上生长（底边保持锚定，不把头部顶飞）
    frame_rect = (0, 0, 1920, 1080)
    collapsed_xy = place(frame_rect, (320, 44), (0.5, 0.85), base_h=44)
    expanded_xy = place(frame_rect, (352, 260), (0.5, 0.85), base_h=44)
    assert expanded_xy[1] + 260 == collapsed_xy[1] + 44
    # 新配置持久化与范围校验
    from gamepad import Controls
    with tempfile.TemporaryDirectory() as td2:
        cp = Path(td2) / 'controls.json'
        cp.write_text('{"position":null}', encoding='utf8')
        c = Controls(cp)
        assert c.position is None
        c.hud_lock = True
        c.hud_scale = 1.2
        c.hud_alpha = 0.7
        c.save()
        c2 = Controls(cp)
        assert c2.hud_lock is True and c2.hud_scale == 1.2 and c2.hud_alpha == 0.7
    print('PASS spring_island (overshoot, interruptible velocity, aura morph, portrait framing, hud polish)')


def test_hud_interactions():
    from unittest.mock import patch
    import win32api
    import win32con as wc
    import win32gui as gui
    from guide import PASS_THROUGH
    from locator import Fix

    r, g, tmp = create()
    panel = None
    try:
        # 1. 纯键鼠（未检测到手柄端口）默认显示键鼠键帽
        r.pad.device.port = None
        assert r.play.active_device() == '键鼠'
        r.play.device_explicit = True
        r.play.device = '手柄'
        assert r.play.active_device() == '手柄'
        r.play.device_explicit = False

        # 2. 长按进度与倒计时剩余比例计算
        r.pad.action = 'mark'
        r.pad.started = 100.0
        frac, emerald = r.play.hold_progress(100.5)
        assert abs(frac - 0.5) < 0.01 and emerald is True
        r.pad.action = None
        r.play.keys.pending = ('undo', 1, 200.0)
        frac2, emerald2 = r.play.hold_progress(200.4)
        assert abs(frac2 - 0.4) < 0.01 and emerald2 is False
        r.play.keys.pending = None

        r.play.peek = 'map'
        r.play.until = 307.0
        r.play.peek_total = 7.0
        rem = r.play.peek_remaining(303.5)
        assert rem is not None and abs(rem - 0.5) < 0.01

        # 3. 鼠标穿透动态切换 + 展开态点 minus / 右键只收起卡片不最小化主窗
        left = win32api.GetSystemMetrics(76) + win32api.GetSystemMetrics(78) + 220
        r.ui.chests()
        r.manual(Fix(1248, 1691, 288, 0.66))
        r.frame_rect = (left, 0, 1920, 1080)
        r.live = True
        r.status = '已定位'
        r.render()
        # Tk 初始化可能短暂改变前台。等面板就绪再绑定，避免用已失效的旧句柄。
        r.root.update_idletasks()
        fg = gui.GetForegroundWindow()
        if not fg or fg == r.play.panel():
            panel = gui.CreateWindowEx(wc.WS_EX_TOOLWINDOW, 'Static', 'Radar HUD input test',
                                       wc.WS_POPUP, left, 20, 120, 80, 0, 0, 0, None)
            gui.ShowWindow(panel, wc.SW_SHOW)
            r.play.activate(panel)
            fg = panel
        assert gui.GetForegroundWindow() == fg
        r.play.focus(fg)
        r.play.peek = 'map'
        r.play.until = time.monotonic() + 7.0
        r.play.peek_total = 7.0
        r.update_guide()
        hud = r.guide
        assert hud.surface is not None
        assert gui.GetForegroundWindow() == fg
        hwnd = hud.surface.hwnd
        assert not (gui.GetWindowLong(hwnd, wc.GWL_EXSTYLE) & wc.WS_EX_TRANSPARENT)

        r.pad.hud_lock = True
        hud.present()
        assert (gui.GetWindowLong(hwnd, wc.GWL_EXSTYLE) & PASS_THROUGH) == PASS_THROUGH
        r.pad.hud_lock = False
        hud.present()
        assert not (gui.GetWindowLong(hwnd, wc.GWL_EXSTYLE) & wc.WS_EX_TRANSPARENT)

        # 展开态点 minus：只收起卡片，不最小化主窗
        with patch.object(r, 'minimize') as mock_min:
            hud.surface.pending = 'minimize'
            hud.pointer()
            assert r.play.peek is None
            mock_min.assert_not_called()

        # 展开态右键 collapse：快速收起卡片
        r.play.peek = 'detail'
        hud.surface.pending = 'collapse'
        hud.pointer()
        assert r.play.peek is None
        print('PASS hud_interactions (passthrough, collapse-vs-minimize, hold progress, active_device)')
    finally:
        r.guide.close()
        if panel:
            gui.DestroyWindow(panel)
        r.root.destroy()
        tmp.cleanup()


if __name__ == '__main__':
    test_respawn_store()
    test_profile_store()
    test_share_code()
    test_manual_update_check()
    test_locator_motion_predict()
    test_offline_map()
    test_web_panel_api()
    test_ingame_mouse_actions()
    test_spring_island()
    test_hud_interactions()
    print('ALL BATCH2 TESTS PASSED')
