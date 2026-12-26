"""只解析玩家包中的 JSON 数据和 WebP，不加载其脚本或网页。"""
from contextlib import nullcontext
import json
import re
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from collections.abc import Callable
from PIL import Image

AUTHOR = 'https://github.com/Mercynuonuo/gucia-library-map'
CREDIT = 'Gucia Library · Hyperlayer · ' + AUTHOR
REPORT = Callable[[str], None]
MB = 1024 * 1024
CHESTS = ('chest_white', 'Chest_Medium', 'chest_gold')
PUZZLES = ('explore_wallgame', '', 'explore_grid', 'code', '', 'explore_scene',
           'explore_restart', 'explore_calibrate', 'explore_repair')
GROUPS = {
    '节庆箱': 'chest_sky', '保险箱': 'chest_safe', '解谜': ' '.join(PUZZLES),
    '包裹': 'explore_LostPackage', '邮筒': 'MailBox',
    '藏品': 'gather_paper gather_painting gather_phonograph gather_notice catalog_book catalog_story collect_special',
    '槲寄生': 'gather_mistletoe', '小罐螺': 'gather_snail', '白砂': 'gather_whitesand',
    '电激核心': 'gather_electrocore', '强敌': 'explore_boss',
    '清剿': 'explore_danger explore_rescue explore_erosion', '委托': 'explore_cell explore_cat',
    '危机': 'explore_crisis', '噩梦': 'explore_nightmare', '思维图钉': 'explore_pin',
    '误锁电门': 'explore_doorlock', '可疑区域': 'explore_suspect',
}
FILES = ('city.png', 'streets_tiles.zip', 'chests.json', 'districts.json',
         'explore.json', 'quests.json', 'gucia.json', 'atlas', 'puzzles')
CATALOG_ITEMS = ('catalog_book', 'catalog_story', 'collect_special')
TABLE_HEADER = re.compile(
    r'^\(\(tables\)\s*=>\s*\{\s*'
    r'const\s+points\s*=\s*\[\];\s*'
    r'for\s*\(const\s*\[fields,\s*columns,\s*records\]\s*of\s*tables\)\s*\{\s*'
    r'for\s*\(const\s+row\s+of\s+records\)\s*\{\s*'
    r'const\s+point\s*=\s*\{\};\s*'
    r'for\s*\(let\s+i\s*=\s*0;\s*i\s*<\s*fields\.length;\s*i\+\+\)\s*'
    r'point\[fields\[i\]\]\s*=\s*row\[columns\[i\]\];\s*'
    r'points\[row\[0\]\]\s*=\s*point;\s*'
    r'\}\s*\}\s*return\s+points;\s*\}\)\('
)


def decode_tables(value: str) -> list[dict]:
    match = TABLE_HEADER.match(value)
    if not match:
        raise ValueError('data.js 格式不兼容，请使用作者发布的完整地图包。')
    rest = value[match.end():].lstrip()
    tables, end = json.JSONDecoder().raw_decode(rest)
    if not rest[end:].lstrip().startswith(')') or not isinstance(tables, list):
        raise ValueError('data.js 表格格式无效，请使用作者发布的完整地图包。')
    points: dict[int, dict] = {}
    for table in tables:
        if not isinstance(table, list) or len(table) != 3:
            raise ValueError('data.js 表格结构异常。')
        fields, columns, records = table
        if (not isinstance(fields, list) or not isinstance(columns, list)
                or not isinstance(records, list) or len(fields) != len(columns)
                or any(not isinstance(f, str) for f in fields)
                or any(type(c) is not int or c < 0 for c in columns)):
            raise ValueError('data.js 表头定义无效。')
        for row in records:
            if not isinstance(row, list) or not row or type(row[0]) is not int:
                raise ValueError('data.js 点位索引无效。')
            idx = row[0]
            if idx < 0 or idx >= 10000 or idx in points or any(c >= len(row) for c in columns):
                raise ValueError('data.js 点位数据越界或重复。')
            points[idx] = {fields[i]: row[columns[i]] for i in range(len(fields))}
    if not points or len(points) != max(points) + 1:
        raise ValueError('data.js 点位表不完整。')
    return [points[i] for i in range(len(points))]


def ready(path: Path) -> bool:
    return all((path / name).is_dir() if name in ('atlas', 'puzzles') else
               (path / name).is_file() for name in FILES)


class Pack:
    def __init__(self, source: Path, archive: ZipFile | None):
        self.archive = archive
        self.root = source.resolve()
        self.prefix = ''
        if archive:
            roots = [n[:-7] for n in archive.namelist()
                     if re.fullmatch(r'(?:[^/]+/)?data\.js', n)]
            if len(roots) != 1:
                raise ValueError('请选择完整的 Gucia Library 地图 ZIP。')
            self.prefix = roots[0]
        elif not (source / 'data.js').is_file():
            raise ValueError('请选择包含 data.js 和 assets 的地图文件夹。')
        self.remaining = 512 * MB

    def read(self, name: str, limit: int = 8 * MB) -> bytes:
        if not re.fullmatch(r'[\w.-]+\.js|assets/(?:[\w .-]+/)*[\w .-]+\.webp', name):
            raise ValueError('地图包里的资源路径无效。')
        if any(part.strip(' .') == '' for part in name.split('/')):
            raise ValueError('地图包里有越界路径。')
        if self.archive:
            try:
                handle = self.archive.open(self.prefix + name)
            except KeyError:
                raise ValueError(f'地图包缺少 {name}') from None
        else:
            path = (self.root / name).resolve()
            if not path.is_relative_to(self.root):
                raise ValueError('资源超出了地图文件夹。')
            handle = path.open('rb')
        with handle:
            data = handle.read(limit + 1)
        self.remaining -= len(data)
        if len(data) > limit or self.remaining < 0:
            raise ValueError('地图包内的文件过大。')
        return data

    def data(self, name: str, key: str):
        text = self.read(name + '.js').decode('utf-8-sig')
        _, sep, value = text.partition(key + ' =')
        if not sep:
            raise ValueError(f'{name}.js 格式不兼容，请使用作者发布的完整地图包。')
        payload = value.lstrip()
        if key == 'const markersData' and payload.startswith('((tables)'):
            return decode_tables(payload)
        return json.JSONDecoder().raw_decode(payload)[0]

    def image(self, name: str, dest: Path, size: tuple | None = None):
        data = self.read(name.removeprefix('./'))
        with Image.open(BytesIO(data), formats=['WEBP']) as im:
            if im.width * im.height > 16_000_000 or im.is_animated or (size and im.size != size):
                raise ValueError(f'图片尺寸异常，请检查 {name}')
            im.load()
        dest.write_bytes(data)


def build_map(pack: Pack, out: Path, report: REPORT):
    report('正在校准底图并生成高清街道…')
    with Image.open(BytesIO(pack.read('assets/map.webp', 32 * MB)), formats=['WEBP']) as im:
        if im.size != (6144, 4096) or im.is_animated:
            raise ValueError('当前只支持 6144 × 4096 的 Gucia 底图。')
        im.resize((3072, 2048)).save(out / 'city.png', compress_level=1)
        with ZipFile(out / 'streets_tiles.zip', 'w') as tiles:
            for x in range(24):
                report(f'正在生成高清街道  ·  {x+1} / 24')
                for y in range(16):
                    tile = im.crop((x*256, y*256, (x+1)*256, (y+1)*256))
                    buf = BytesIO()
                    tile.save(buf, 'WEBP', quality=90, method=2)
                    tiles.writestr(f'{x}-{y}.webp', buf.getvalue())


def xy(pos: list) -> list[float]:
    y, x = pos[:2]
    if not (0 <= x <= 6144 and 0 <= y <= 4096):
        raise ValueError('点位超出地图范围。')
    return [round(x/2, 3), round((4096-y)/2, 3)]


def check_id(key: str):
    if not re.fullmatch('[A-Z]{2}[0-9]{4}', key):
        raise ValueError('地图包点位编号不兼容。')


def indoors(pack: Pack, out: Path) -> tuple[dict, dict]:
    floors, entries = {}, {}
    for scene in pack.data('indoor-data', 'window.INDOOR')['scenes']:
        if not scene['entries']:
            raise ValueError('室内地图缺少入口。')
        for f in scene['floors']:
            key = f['id']
            if not re.fullmatch('floor_[0-9]{5}', key):
                raise ValueError('楼层编号不兼容。')
            size = f['w'], f['h']
            x, y, width, height = f['box']
            if not (0 < width <= size[0] and 0 < height <= size[1] and
                    0 <= x <= size[0]-width and 0 <= y <= size[1]-height):
                raise ValueError('室内地图裁切范围无效。')
            pack.image(f['img'], out / 'atlas' / (key + '.webp'), size)
            floors[key] = dict(name=scene['name'].split('·')[0], label=f['label'],
                               size=size, box=f['box'], scene=scene['id'])
        for e in scene['entries']:
            key = e['id']
            check_id(key)
            pack.image(e['img'], out / 'atlas' / (key + '.webp'))
            x, y = xy(e['pos'])
            entries[key] = dict(scene=scene['id'], x=x, y=y)
    return floors, entries


def mission(p: dict, area: int, lang: dict) -> dict:
    data = dict(title=p['title'] or p['id'], area=area, pos=xy(p['pos']))
    if p['itemId'] == 'explore_rumor':
        return dict(data, kind='流言', bounds=[xy(v) for v in p['range']],
                    clue=p.get('note') or '在标注范围内查找线索。')
    tag = p['categoryId']
    meta = p[tag]
    gate = lang.get(meta.get('gate'), '')
    phase = next((i for i, name in enumerate(('回归','档案','案发','警局','验真','车间'), 1)
                  if f'《{name}》' in gate), 0)
    ranges = [xy(v) + [v[2]/2] for v in meta.get('ranges', [])]
    steps = [lang[k] for k in [meta.get('first'), *meta.get('steps', []), *meta.get('notes', [])] if k in lang]
    if len(ranges) > 1:
        steps = [f'前往第 {i+1} 处标注范围' for i in range(len(ranges))]
    return dict(data, kind='差事' if tag == 'errand' else '轶闻', phase=phase, gate=gate,
                role=lang.get(meta.get('role'), '前往标注位置'), story=lang.get(meta.get('hint'), ''),
                steps=steps[:5] or ['前往标注位置，按游戏提示继续'], ranges=ranges, needs=[], rep=0,
                caution='仅显示 Library 提示，完整条件以游戏内为准。')


def save(path: Path, data: dict):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False), 'utf8')


def point_hint(p: dict) -> str:
    parts = [text for text in ((p.get('rewardNote') or p.get('note') or '').strip(),) if text]
    cat = p.get('catalog')
    if isinstance(cat, dict):
        for label, field in (('', 'hint'), ('前置：', 'gate'), ('地点：', 'place'), ('人物：', 'speakers')):
            val = str(cat.get(field) or '').strip()
            if val and val not in parts:
                parts.append(label + val)
    return '；'.join(parts)


def add_spot(p: dict, row: list, layers: dict, codes: dict) -> int:
    key, item = p['id'], p['itemId']
    number = int(key, 36)
    name = p['name'].rsplit('-', 1)[0]
    if item in CATALOG_ITEMS:
        title = (p.get('title') or '').strip()
        if title and title not in name:
            name = f'{name}·{title}'
    if item == 'chest_safe':
        match = re.search(r'密码是?[:：\s]*([0-9]{4})(?!\d)', p.get('note', ''))
        if match:
            item, name = 'code', '觅闻锁箱'
            codes[number] = match[1]
        else:
            name = '保险箱'
    group = next((g for g, items in GROUPS.items() if item in items.split()), None)
    if group is None:
        raise ValueError(f'暂不支持此点位类型 {item}，请更新助手。')
    layer = layers[group]
    if group == '解谜':
        t = PUZZLES.index(item)
        layer['names'][t] = name
    else:
        if name not in layer['names']:
            layer['names'].append(name)
        t = layer['names'].index(name)
    layer['points'].append([number, *row[:2], t, *row[2:]])
    return -((list(layers).index(group)+1)*10**10 + number)


def build_points(pack: Pack, out: Path, report: REPORT) -> str:
    regions = {r['name']: [xy(p) for p in r['points']] for r in pack.data('data', 'const DEFAULT_REGIONS')}
    if len(regions) != 12 or any(len(poly) < 3 for poly in regions.values()):
        raise ValueError('地图分区不完整。')
    areas = list(regions)
    floors, entries = indoors(pack, out)
    routes = pack.data('surface-routes', 'const SURFACE_ROUTES')
    heights = {key: z for group in routes.values() for route in group
               for key, z in [[route['pin'], route['z']], *route['stops']]}
    lang = pack.data('i18n-data', 'window.I18N')['zh']
    markers = pack.data('data', 'const markersData')
    if not markers or len(markers) > 10000 or len({p['id'] for p in markers}) != len(markers):
        raise ValueError('点位数据缺失、重复或过大。')
    chests, info, quests, codes = [], {}, {}, {}
    layers = {g: dict(title=g, names=[], points=[]) for g in GROUPS}
    layers['解谜']['names'] = [''] * len(PUZZLES)
    for i, p in enumerate(markers):
        if i % 20 == 0:
            report(f'正在核对点位和实景图  ·  {i} / {len(markers)}')
        key, item = p['id'], p['itemId']
        check_id(key)
        area = areas.index((p.get('region') or p['name'].rsplit('-', 1)[-1]).split('·')[0])
        if item == 'explore_rumor' or p['categoryId'] in ('errand', 'anecdote'):
            quests[key] = mission(p, area, lang)
            if p.get('image'):
                pack.image(p['image'], out / 'puzzles' / (key + '.webp'))
            continue
        x, y = xy(p['pos'])
        record = dict(id=key, hint=point_hint(p))
        if key in heights:
            record['z'] = heights[key]
        if indoor := p.get('indoor'):
            if floors[indoor['f']]['scene'] != indoor['s']:
                raise ValueError(f'{key} 楼层不匹配。')
            record.update(floor=indoor['f'], xy=[indoor['x'], indoor['y']])
        row = [x*2, y*2, area, int(bool(indoor))]
        if item in CHESTS:
            num = int(key, 36)
            chests.append([num, *row[:2], CHESTS.index(item), area, row[-1]])
            pack.image(p['image'], out / 'atlas' / (key + '.webp'))
        else:
            num = add_spot(p, row, layers, codes)
            if p.get('image'):
                pack.image(p['image'], out / 'puzzles' / (key + '.webp'))
        info[num] = record
    if not chests or not floors or not quests or not any(v.get('kind') == '差事' for v in quests.values()):
        raise ValueError('缺少宝箱、楼层或任务数据。')
    save(out/'districts.json', dict(source=CREDIT, regions=regions))
    save(out/'chests.json', dict(source=CREDIT, districts=areas, points=chests))
    save(out/'quests.json', quests)
    layers = {'enigma' if k == '解谜' else k:v for k,v in layers.items()}
    save(out/'explore.json', dict(source=CREDIT, layers=layers, codes=codes))
    save(out/'gucia.json', dict(source=CREDIT, scheme='region-blocks-v1', points=info,
                                floors=floors, entries=entries, extra=[]))
    return f'{len(markers)} 个点位  ·  {len(chests)} 个常规宝箱  ·  {len(floors)} 张楼层图'


def install(source: Path, dest: Path, report: REPORT = lambda _: None) -> str:
    if not source:
        raise ValueError('请选择本地 ZIP 或已解压的地图文件夹。')
    with TemporaryDirectory(dir=dest.parent, prefix='gucia-') as temp:
        work = Path(temp)
        report('正在检查 Gucia Library 地图包…')
        new = work / 'new'
        (new / 'atlas').mkdir(parents=True)
        (new / 'puzzles').mkdir()
        with (nullcontext() if source.is_dir() else ZipFile(source)) as archive:
            pack = Pack(source, archive)
            result = build_points(pack, new, report)
            build_map(pack, new, report)
        report('正在保存地图…')
        old = work / 'previous'
        if dest.exists():
            if dest.is_symlink() or dest.is_junction() or not (dest / 'gucia.json').is_file():
                raise ValueError('地图目录存在其他文件，已停止以保护原文件。')
            previous = json.loads((dest / 'gucia.json').read_text('utf8'))
            if previous.get('source') != CREDIT or set(p.name for p in dest.iterdir()) - set(FILES):
                raise ValueError('地图目录中有其他文件，已停止以保护原文件。')
            if any(not re.fullmatch(r'(?:floor_[0-9]{5}|[A-Z]{2}[0-9]{4})\.webp', p.name)
                   or not p.is_file() for folder in ('atlas', 'puzzles') for p in (dest / folder).glob('*')):
                raise ValueError('地图目录中有额外文件，请先移出后重试。')
            dest.rename(old)
        try:
            new.rename(dest)
        except OSError:
            if old.exists():
                old.rename(dest)
            raise
        return result
