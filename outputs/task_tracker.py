"""只匹配提示区中的明确结果。任务栏的目标单独处理，不作为完成证据。"""
import json
import math
import re
import unicodedata
from collections import deque
from collections.abc import Collection
from zlib import crc32
from dataclasses import dataclass, field
from functools import lru_cache
from locator import BASE, LIBRARY, Fix
from quests import QUESTS, QIDS, close_enough
from atlas_data import BY_ID, INFO
from explore import CHESTS

LOCAL = ('解谜','密码箱','强敌','清剿','委托','危机','噩梦')
# 只扩展整条结果横幅，不能把左侧目标、操作指令或奖励名当成通关。
PUZZLE_RESULTS = {
    '重现街景':('街景已重现','已复原街景','已重现街景','街景复原成功','街景重现成功','街景复原完成'),
    '关闭故障电网':('故障电网关闭成功','故障电网关闭完成'),
    '校准故障灯具':('故障灯具校准成功','故障灯具校准完成'),
    '重启极锥':('已重启极锥','极锥重启成功','极锥重启完成'),
    '古迹修复':('已修复古迹','古迹修复完成'),
}
PUZZLE_BANNERS = {s:name for name,rows in PUZZLE_RESULTS.items() for s in (*rows,name+'完成',name+'成功')}
PUZZLE_TITLES = {name:{name,*(name[:i]+name[i+1:] for i in range(len(name)))} for name in PUZZLE_RESULTS}
ALIASES = {'靠不住的助手':'蹩脚的助手','政务办公室办事指南':'政务公所办事指南',
           '故障电网':'关闭故障电网','故障灯具':'校准故障灯具','极锥已重启':'重启极锥',
           '古迹已修复':'古迹修复','街景已复原':'重现街景'}
POSITIVE = re.compile(r'(?:任务|差事|委托|轶闻|挑战|解谜|清剿|修复|探索)(?:已?完成|成功)|流言(?:已?收录|已?解锁)|已(?:收录|解锁)流言|已完成|已关闭|已重启|已修复|已校准|已开启|已复原')
NEGATIVE = re.compile(r'未|失败|进行中|更新|取消|可完成|完成度|已完成\d|尚需|放弃|子任务|(?:阶段|目标|步骤)已?完成|已完成(?:阶段|目标|步骤)')
REWARD = re.compile(r'(?:反应釜晶体[xX]?(?:20|30)|声望[xX]?200|盎司[xX]?1[05]000)(?!\d)')
SAFE_OPEN = re.compile(r'保险箱(?:已(?:开启|打开|解锁)|开启成功|解锁成功|打开成功)|(?:成功开启|成功打开|已开启|已打开|已解锁)保险箱')
CODE_NAME = r'(?:觅闻锁箱|密码锁箱|密码箱|锁箱)'
CODE_OPEN = re.compile(CODE_NAME+r'(?:已开启|已打开|已解锁|开启成功|解锁成功|打开成功)|'
                       r'(?:成功开启|成功打开|已开启|已打开|已解锁)'+CODE_NAME)
CODE_ACTION = re.compile(r'输入密码|密码箱|密码锁箱|觅闻锁箱|开启锁箱|打开锁箱')
CODE_RESULT = re.compile(r'密码(?:输入)?正确|密码验证成功|解锁成功')
CODE_FAIL = re.compile(r'错误|不正确|不匹配|失败|取消|未成功|未开启|已中断')
# Windows 中文识别在交互栏把“撬锁”读成过“橇锁”。
LOCK_ACTION = re.compile('[撬橇]锁|开锁|[撬橇]开|保险箱')
LOCK_RESULT = re.compile('[撬橇]锁成功|开锁成功|成功[撬橇]开')
HIGH_SAFES = {BY_ID[k] for k in ('SF1001','SF0703','SF0503','SF0001') if k in BY_ID}


CHEST_ACTION = re.compile(r'(?:[开丌廾][启啓啟]|打开)[宝宔寶主][箱筘箝]')
# 连同夹杂的字母一起检查，避免把亮底的 10j0 截成 10。
LOOT = re.compile(r'(反应[釜斧莹]?晶体|[盎盍]司|(?:反应金晶体|[金盗]司)(?=[xX]?\d)|声望)[xX]?([\dA-Za-z]*)')


BASIC = {'晶体':5,'盎司':1000,'声望':10}
STANDARD = {'晶体':10,'盎司':2000,'声望':20}
PRECIOUS = {'晶体':20,'盎司':4000,'声望':40}
CHEST_LOOT = {'基础':BASIC,'精工':STANDARD,'珍藏':PRECIOUS}
PROMPT_RADIUS = 8
CHEST_WAIT = 7.
MERGE_WINDOW = 2.2
LOCK_WAIT = 90.
SAFE_OPEN_WINDOW = 4.5
RUN_WAIT = 3.2
RUN_RADIUS = 48  # 地图像素，约 36 米
HIGH = {'晶体':50,'盎司':1500,'声望':30}
FRACTION = re.compile(r'\d\s*[/／⁄∕]')
QUANTITY = re.compile(r'[×✕xX＊*\\]\s*\d')
DOUBLE = re.compile(r'[×✕xX\\]\s*2\s*$')


def reward_row(line: str) -> str:
    # 保留乘号和括号直到纠错完成。只改奖励栏，不改任务名或交互文字。
    row = ''.join(unicodedata.normalize('NFKC',line).split())
    row = re.sub(r'[×✕\\](?=\d)','x',row)
    row = re.sub(r'[×✕xX\\][lI]\(\)$','x10',row)
    row = re.sub(r'反应[釜金签]品体','反应釜晶体',row)
    row = re.sub(r'(?<=晶体)巧$','x5',row)
    row = re.sub(r'^盗?益司(?=[xX]?\d|$)','盎司',row)
    row = re.sub(r'^产望(?=[xX]?\d|$)','声望',row)
    row = re.sub(r'^[产声]里(?=[xX]\d{1,3}$)','声望',row)
    # clean 会去掉负号。只忽略明确的支出行，不让它否决同栏的正常奖励。
    if re.search(r'扣除|消耗|支付|(?:晶体|盎司|声望)[-−]\d',row):
        return ''
    return row


def reputation_gain(banner: list[str]) -> int | None:
    for line in banner:
        # 只读整行增量，不把「声望值 2565/5875」的分子或分母当成奖励。
        row = ''.join(unicodedata.normalize('NFKC',line).split())
        if match:=re.fullmatch(r'(?:声望值[+礻《]|望值\+)(\d{1,3})[.。]?',row):
            return int(match[1]) or None
    return None


def chest_loot(lines: list[str]) -> dict[str,int | None] | None:
    items = {}
    rows = []
    for line in lines:
        row = reward_row(line)
        # clean 会把进度 2/0 拼成 20。仅放行 ONNX 在完整盎司数量末尾多读的单个斜杠。
        if FRACTION.search(line) and not re.fullmatch(r'盎司[xX]\d{4}/',row):
            return None
        if row=='巧' and rows and rows[-1].endswith('晶体'):
            row = 'x5'
        # Windows 会把数量拆到下一行。若先读到了数量，不把下一项的数值拼给上一项。
        if (rows and rows[-1].endswith(('晶体','司','望'))
                and not (len(rows)>1 and re.fullmatch(r'[xX]\d+',rows[-2]))
                and re.fullmatch(r'[xX](?!2$)\d{1,6}',row.replace(',',''))):
            rows[-1] += clean(row)
        else:
            rows.append(clean(row))
    for label,digits in LOOT.findall(' '.join(rows)):
        name = '晶体' if label.endswith('晶体') else '盎司' if label.endswith('司') else '声望'
        amount = int(digits) if digits.isdecimal() and len(digits)<=6 else None
        if amount and items.get(name) not in (None,amount):
            return None
        items[name] = amount or items.get(name)
    # 声望标签淡出后，只有前两种货币、研究和书签两项 ×2 均在时才接末行独立数量。
    if ('声望' not in items and items.get('晶体') and items.get('盎司') and len(rows)>=5
            and re.fullmatch(r'[xX]\d{1,3}',rows[-1]) and DOUBLE.search(rows[-2])
            and sum(bool(DOUBLE.search(row)) for row in rows)==2
            and any('研究' in row for row in rows) and any('书签' in row or '纸质' in row for row in rows)):
        # 无标签的尾数只能补漏，不能推翻普通箱已有的两项。
        full = {**items,'声望':int(rows[-1][1:])}
        if full in CHEST_LOOT.values() or full==HIGH:
            return full
    return items


@lru_cache(maxsize=512)
def fuzzy_name(name: str) -> re.Pattern:
    # 每个位置只容许一次替换、漏字或多字。名称已由 clean 限定成字母和数字。
    variants = [name[:i]+'.?'+name[i+1:] for i in range(len(name))]
    variants += [name[:i]+'.'+name[i:] for i in range(1,len(name))]
    return re.compile('|'.join(variants))


def safe_reward(lines:list[str],num:int) -> bool:
    # 仅接纳已核对的奖励行和独立的数量，其他物品的 x10 等不能替代缺失项。
    expected = HIGH if num in HIGH_SAFES else STANDARD
    loot = chest_loot(lines)
    if loot is None or any(v is not None and v!=expected[k] for k,v in loot.items()):
        return False
    amounts = {v for v in loot.values() if v is not None}
    for line in lines:
        match = re.fullmatch(r'[xX](\d{1,6})',reward_row(line).replace(',',''))
        if match and (amount:=int(match[1])):
            amounts.add(amount)
    return amounts==set(expected.values())


def clean(s:str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKC',s) if c.isalnum())


def signature(s:str) -> str:
    return f'{len(s)}-{crc32(s.encode())}'


@lru_cache(maxsize=1)
def objectives():
    path = BASE/'objectives.json'
    return json.loads(path.read_text('utf8')) if path.is_file() else {}


def objective(text:str, title:int|None) -> tuple[int,int]|None:
    if BASE==LIBRARY:
        if not title:
            return None
        from public_guides import detect_step
        q = QUESTS[title]
        step = detect_step(text,q['id'],q['title'])
        return (title,step) if step is not None else None
    tokens = objectives()
    prefix = QUESTS[title]['id'] if title else ''
    # 优先完整的长匹配，短而常见的动作必须有任务名。
    for size in (14,8,7,6,5,4):
        hits = set()
        for start in range(len(text)-size+1):
            item = tokens.get(prefix+signature(text[start:start+size]))
            if item and (QIDS[item[0]]==title or (title is None and size>=8)):
                hits.add((QIDS[item[0]],item[1]))
        if hits:
            return next(iter(hits)) if len(hits)==1 else None
    return None


@dataclass
class ChestPosition:
    at: float
    fix: Fix | None
    ids: tuple[int,...]
    locks: tuple[int,...]


@dataclass
class ChestWatch:
    ids: tuple[int,...]
    near: float
    last: float
    clean: int = 0
    strong_at: float | None = None
    previous: Fix | None = None
    started: float | None = None
    verified: bool = False
    parts: dict[str,int | None] = field(default_factory=dict)
    tier: int | None = None
    images: int = 0
    extra_rows: bool = False
    distant: bool = False


@dataclass
class Recall:
    num: int
    at: float
    paid: bool
    reminded: bool = False


@dataclass
class SafeOpening:
    prompts: int = 1
    numeric_at: float | None = None


@dataclass
class StreetWatch:
    num: int
    last: float
    clean: int = 0
    paid: float | None = None
    parts: dict[str,int | None] = field(default_factory=dict)
    reads: int = 0
    misses: int = 0
    basic_image: bool = False

    def grace(self,fix: Fix | None) -> float:
        # 仅邮筒已读出数字并恢复可靠定位时，容纳三帧遮挡和随后一帧恢复。
        return 1.2 if self.reads and fix and fix.score>=.65 else STREET_GRACE


@dataclass
class SceneWatch:
    num: int
    seen: float
    clean: int = 0
    missing: int = 0
    paid: float | None = None
    parts: dict[str,int | None] = field(default_factory=dict)
    book: bool = False
    double: bool = False
    weak: int = 0
    tier: int | None = None


STREET_WINDOW = 2.5
MAIL_WINDOW = 3.
STREET_GRACE = .85
PACKAGE_APPROACH = 14  # 只提前观察空栏，拾取归属仍使用原来的交互半径。
FESTIVAL_APPROACH = 14
FESTIVAL_FOLLOW = 16
# 末尾的 0 偶尔被识别成 ℃、O 或 @，数量之间还可能夹杂标点。
PACKAGE_NAME = r'迷失包[裹裏裡里]'
PACKAGE = re.compile(PACKAGE_NAME+r'(?:[×✕xX*][\x60!]?)?1')
PACKAGE_TASK = re.compile(r'交付|提交|上交|寻找|收集|任务|进度|需要|尚需|还需|累计|未获得|未拾取|'
                          r'(?:任.?|务|交.{1,2})迷失包|\d[/⁄∕]')
PACKAGE_OTHER = re.compile(r'迷失包装|(?:[×✕xX*][\x60!]?|'+PACKAGE_NAME+r')(?:[02-9]|1[°Oo@]|1.*\d)')


def package_conflict(lines: list[str], *, review: bool = False) -> str:
    # 尾数、分母和任务前缀可能被分到另一行。补读时原识别甚至会漏掉物品名。
    text = ''.join(unicodedata.normalize('NFKC',''.join(lines)).split())
    start = 0 if review else max(0,text.find('迷失包'))
    if re.search(r'[/⁄∕%]',text):
        return '包裹数量含进度或百分比'
    if PACKAGE_TASK.search(text):
        return '包裹文字属于任务提示'
    return '包裹名称或数量冲突' if PACKAGE_OTHER.search(text,start) else ''


def package_reward(lines: list[str]) -> bool:
    # 肯定证据必须来自同一行，反证检查完整奖励栏。
    rows = (''.join(unicodedata.normalize('NFKC',row).split()) for row in lines)
    return any(PACKAGE.search(row) for row in rows) and not package_conflict(lines)


def conflicting_loot(loot,category: str) -> bool:
    expected = CHEST_LOOT[category]
    return any(v is not None and v!=expected[k] for k,v in loot.items())


def merge_loot(parts: dict[str,int | None],loot: dict[str,int | None]) -> bool:
    # 本帧全部通过才写入，不能在最后一行冲突时留下前几行。
    if any(v is not None and parts.get(k) not in (None,v) for k,v in loot.items()):
        return False
    for kind,value in loot.items():
        if parts.get(kind) is None:
            parts[kind] = value
    return True


def merge_error(parts: dict[str,int | None], loot: dict[str,int | None] | None,
                elapsed: float, window: float = MERGE_WINDOW) -> str | None:
    if loot is None:
        return '同帧奖励数值冲突'
    if not 0 <= elapsed <= window:
        return '奖励合流超时'
    if not merge_loot(parts,loot):
        return '跨帧奖励数值冲突'
    return None


class Tracker:
    def __init__(self,spots,report=None):
        self.report = report or (lambda *args: None)
        self.spots = spots
        self.names = {}
        for n,s in spots.items():
            if n in QUESTS or s.category in LOCAL:
                self.names.setdefault(clean(s.name),[]).append(n)
        self.missions = {name:ns[0] for name,ns in self.names.items()
                         if len(ns)==1 and QUESTS.get(ns[0],{}).get('role')}
        self.current = self.step = self.last_goal = None
        self.last_event = None
        self.last_time = self.seen = 0.
        self.suppressed = set()
        self.safes = {n:s for n,s in spots.items() if s.category=='保险箱'}
        self.codes = {n:s for n,s in spots.items() if s.category=='密码箱'}
        self.street = {n:s for n,s in spots.items() if s.category in ('包裹','邮筒')}
        self.puzzles = {n:s.name for n,s in spots.items() if s.category=='解谜' and s.name in PUZZLE_RESULTS}
        self.reward_sources = {n:s for n,s in spots.items()
                               if s.category in (*CHESTS,'节庆箱','保险箱','密码箱','邮筒','解谜')}
        self.street_watch: StreetWatch | None = None
        self.package_entry: StreetWatch | None = None
        self.festivals = {n:s for n,s in spots.items() if s.category=='节庆箱' and not s.underground}
        self.festival_watch: StreetWatch | None = None
        self.last_package = -10.
        self.wall: tuple[int,float,int,float] | None = None  # 点位、最后一次目标时间、确认次数、截止时间
        self.scene: SceneWatch | None = None
        self.chests = {n:s for n,s in spots.items() if s.category in CHESTS and not s.underground}
        self.chest: tuple[tuple[int,...],float] | None = None
        self.lock: tuple[int,float] | None = None
        self.safe_opening: SafeOpening | None = None
        self.parts: dict[str,int | None] = {}
        self.first_part: float | None = None
        self.last_loot = -10.
        self.task_rewards: dict[str,float] = {}
        self.watch: ChestWatch | None = None
        self.recent: Recall | None = None
        self.nearby: dict[int,set[str]] = {}
        self.chest_tier: int | None = None
        self.positions: deque[ChestPosition] = deque(maxlen=180)
        self.prompts: dict[int,float] = {}

    def record_position(self,fix: Fix | None,now: float) -> None:
        # OCR 返回的是拍摄时刻，不能用稍后跑到的位置覆盖它。
        if self.positions and now<=self.positions[-1].at:
            return
        while self.positions and now-self.positions[0].at>CHEST_WAIT+MERGE_WINDOW:
            self.positions.popleft()
        self.prompts = {n:t for n,t in self.prompts.items() if now-t<=CHEST_WAIT+MERGE_WINDOW}
        # 轨迹与右侧奖励使用相同的观察范围。
        radius = PROMPT_RADIUS if fix and fix.score>=.60 else 6
        locks = tuple(n for group in (self.safes,self.codes) for n,s in group.items()
                      if not s.underground and math.hypot(s.x-fix.x,s.y-fix.y)<=radius
                      ) if fix and fix.score>=.45 else ()
        self.positions.append(ChestPosition(now,fix,self.reward_ids(fix),locks))

    def note_candidates(self,ids: tuple[int,...],now: float) -> None:
        for n in ids:
            self.prompts[n] = max(now,self.prompts.get(n,now))

    def crossed(self,ids: tuple[int,...],start: float,now: float) -> bool:
        # BC1107 与 SF1106 的范围重叠。基础箱有独立奖励档位，原地看到同一锁箱不算换箱。
        initial = ()
        if len(ids)==1 and self.chests[ids[0]].category=='基础':
            origin = next((p for p in reversed(self.positions) if p.at<=start),None)
            if origin and origin.fix and start-origin.at<=.45 and origin.ids==ids and len(origin.locks)==1:
                # 8 像素用于发现风险，只有起点就近在 6 像素内的两只箱子才算原地重叠。
                pair = self.chests[ids[0]],self.spots[origin.locks[0]]
                if all(math.hypot(p.x-origin.fix.x,p.y-origin.fix.y)<=6 for p in pair):
                    initial = origin.locks
        for pos in self.positions:
            if start<pos.at<=now:
                if any(n not in ids for n in pos.ids) or (pos.locks and pos.locks!=initial):
                    return True
                if not pos.locks:
                    initial = ()
        return False

    def running(self,start: float,now: float,*,allow_still: bool=False) -> bool:
        # 只对连续、可信的小步移动放宽距离。遮挡、瞬移不能靠两端的位置补出路径。
        if not 0<now-start<=RUN_WAIT+1.25:
            return False
        previous = None
        steps = 0
        for pos in self.positions:
            if pos.at>now:
                break
            if pos.at<=start:
                previous = pos
                continue
            if (not previous or not previous.fix or not pos.fix or pos.at-previous.at>.95
                    or min(previous.fix.score,pos.fix.score)<.60):
                return False
            distance = math.hypot(pos.fix.x-previous.fix.x,pos.fix.y-previous.fix.y)
            if distance>12:
                return False
            steps += distance>=1
            previous = pos
        return bool((allow_still or steps>=2) and previous and previous.at>start and now-previous.at<=.95)

    def check_path(self,fix: Fix | None,now: float) -> None:
        self.record_position(fix,now)
        if self.chest and self.crossed(*self.chest,now):
            self.cancel_chest('未记：途中经过其他宝箱或锁箱')
        w = self.watch
        if w and self.crossed(w.ids,w.near,now):
            # 漏看按键时，前一只箱子的延迟奖励也不能算给新遇到的同档箱。
            if w.clean>=2 and w.strong_at is not None:
                self.note_candidates(w.ids,w.near)
            self.watch = None
            self.recent = None

    def near_chests(self,fix: Fix | None,under: bool) -> tuple[int,...]:
        if under or not fix or fix.score<.60:
            return ()
        return tuple(n for n,s in self.chests.items() if math.hypot(s.x-fix.x,s.y-fix.y)<=PROMPT_RADIUS)

    def recall(self,now: float,done) -> int | None:
        item = self.recent
        if item and now-item.at>15:
            self.recent = None
            return None
        if (not item or now<item.at or self.lock
                or item.num in done or item.num in self.suppressed):
            return None
        return item.num

    def remember(self,ids,now: float,done,tier=None,loot=None,*,prompt=False):
        # 手动补记只沿用交互或新奖励当时的候选，绝不回退到当前路线首站。
        previous = self.recent
        hits = self.matching_chests(ids,tier,loot or {})
        self.recent = None
        if len(hits)!=1:
            return
        n = hits[0]
        if n in done or n in self.suppressed or not self.unique_chest(n,ids,now):
            return
        nearby = self.neighbors(n)
        if nearby & {'保险箱','密码箱'}:
            return
        numbers = sum(v is not None for v in (loot or {}).values())
        if tier is None and (len(ids)>1 or nearby.intersection(CHESTS)) and numbers<2:
            return
        if prompt or tier is not None or numbers>=2:
            if previous and previous.paid and previous.num==n and 0<=now-previous.at<=MERGE_WINDOW:
                self.recent = previous
            else:
                self.recent = Recall(n,now,tier is not None or numbers>0)

    def same_reward(self,ids,now: float,loot,tier) -> bool:
        # 自动核对超时后，连续显示的同一笔奖励只保留补记机会，不续期。
        item = self.recent
        return bool(item and item.paid and item.num in ids and loot is not None
                    and (not loot and tier is None or now-self.last_loot<=.95)
                    and self.matching_chests((item.num,),tier,loot))

    def reset(self, *, keep_recent: bool = False, keep_lock: bool = False):
        self.street_watch = None
        self.package_entry = None
        self.festival_watch = None
        self.last_package = -10.
        self.wall = None
        self.scene = None
        self.positions.clear()
        self.prompts.clear()
        if not keep_recent:
            self.recent = None
        self.last_goal = self.last_event = None
        self.watch = None
        self.chest = None
        if not keep_lock or not self.lock:
            self.lock = self.first_part = None
            self.safe_opening = None
            self.parts.clear()
            self.last_loot = -10.
        self.task_rewards.clear()

    def collect(self, loot: dict[str,int | None] | None, now: float, tier: int | None = None) -> bool:
        """按首项计时，发生冲突或超时即终止对应的交互。"""
        if self.first_part is None:
            if loot=={} and tier is None:
                return True
            self.first_part = now
        elapsed = now-self.first_part
        error = merge_error(self.parts,loot,elapsed)
        if error and self.chest:
            keep = elapsed>MERGE_WINDOW and self.same_reward(self.chest[0],now,loot,tier)
            self.cancel_chest('未记：开箱'+error,keep_recent=keep)
        elif error and self.lock:
            self.cancel_lock('未记：保险箱'+error)
        return error is None

    def cancel_chest(self, reason: str, keep_recent: bool = False):
        if not keep_recent:
            self.recent = None
        if self.chest:
            self.report(reason,*self.chest[0])
            self.chest = self.first_part = self.watch = None
            self.parts.clear()

    def arm_chest(self,fix: Fix | None,now: float,done: set[int]) -> None:
        ids = self.near_chests(fix,False)
        if not ids:
            nearby = self.reward_ids(fix)
            if self.recent and nearby and self.recent.num not in nearby:
                self.cancel_chest('未记：交互期间出现新邻箱')
            if not fix:
                self.report('未记：开箱缺少定位')
            elif fix.score<.60:
                self.report('未记：开箱定位偏弱',*nearby)
            elif (n:=self.near_lock(fix,False)) is not None:
                self.report('未记：通用开箱提示无法唯一归属锁箱',n)
            else:
                self.report('未记：开箱超出交互范围')
            return
        if self.chest and now-self.chest[1]<=CHEST_WAIT:
            # 定位抖动不能让邻箱或已收点从本次候选里消失。
            ids = tuple(sorted(set(ids).union(self.chest[0])))
        if all(n in done or n in self.suppressed for n in ids):
            self.cancel_chest('未记：点位已收或刚撤销')
            return
        self.parts.clear()
        self.first_part = self.chest_tier = None
        self.chest = ids,now
        self.note_candidates(ids,now)
        self.remember(ids,now,done,prompt=True)
        self.report('交互：开启宝箱，等待新奖励',*ids)

    def chest_event(self,fix,under,now,prompt,text,loot,done,tier=None) -> tuple[int,str] | None:
        # 低档保险箱与精工箱奖励相同。必须由普通箱交互开始，禁止串用开锁结果。
        if (under or self.lock or CODE_FAIL.search(text+prompt) or LOCK_ACTION.search(prompt+text)
                or CODE_ACTION.search(prompt+text) or CODE_RESULT.search(text)
                or POSITIVE.search(text.replace('宝箱已开启','')) or NEGATIVE.search(text+prompt)):
            self.cancel_chest('未记：其他交互、任务结果或取消')
            return None
        if self.chest and now<self.chest[1]:
            if loot!={} or tier is not None:
                self.cancel_chest('未记：奖励早于最近的开箱提示')
            return None
        button = CHEST_ACTION.search(prompt)
        # 提示最后可见时起算。出现第一行后只走合流时钟，残留按键不能重置它。
        if button and not (self.chest and (self.first_part is not None or loot or tier is not None)):
            if loot is None or loot or tier is not None or now-self.last_loot<.75 or POSITIVE.search(prompt):
                self.report('未记：交互提示与已有奖励重叠',*self.near_chests(fix,under))
                self.cancel_chest('未记：交互提示与已有奖励重叠')
                return None
            self.arm_chest(fix,now,done)
            return None
        if not self.chest:
            return None
        ids,start = self.chest
        if self.first_part is None and now-start>CHEST_WAIT:
            self.cancel_chest('未记：开箱等待超时，奖励栏未读出',keep_recent=True)
            return None
        distance = min(math.hypot(self.chests[n].x-fix.x,self.chests[n].y-fix.y) for n in ids) if fix else 0
        extended = distance>36 or (distance>24 and now-start>2.4)
        if (distance>RUN_RADIUS or (distance>24 and not self.running(start,now))
                or (extended and (now-start>RUN_WAIT or len(ids)!=1 or self.neighbors(ids[0])))):
            self.cancel_chest('未记：开箱已远离或移动轨迹中断',keep_recent=True)
            return None
        if not self.collect(loot,now,tier):
            return None
        if self.chest_tier is None:
            self.chest_tier = tier
        hits = self.matching_chests(ids,self.chest_tier,self.parts)
        if not hits or tier not in (None,self.chest_tier):
            mismatch = tier not in (None,self.chest_tier) or not self.matching_chests(ids,self.chest_tier,{})
            self.cancel_chest('未记：开箱图像档位冲突' if mismatch else '未记：开箱奖励数值与档位不符')
            self.watch = None
            return None
        if loot or tier is not None:
            self.remember(ids,now,done,self.chest_tier,self.parts,prompt=True)
        if loot and not button:
            return self.match_chest(ids,hits,done,now,distance>24)
        return None

    def match_chest(self,ids,hits,done,now: float,distant: bool) -> tuple[int,str] | None:
        loot = self.parts
        if len(loot)<2:
            self.report('等待：只识别到一项奖励',*ids)
            return None
        adjacent = len(ids)>1 or self.neighbors(ids[0])
        if (distant or adjacent or self.chests[ids[0]].category=='珍藏') and (len(loot)<3 or None in loot.values()):
            self.report('等待：跑远后缺少完整数值' if distant else '等待：相邻或珍藏宝箱缺少完整数值',*ids)
            return None
        if len(hits)!=1 or not self.unique_chest(hits[0],ids,now):
            self.cancel_chest('未记：无法区分相邻宝箱')
            return None
        n = hits[0]
        if n in done or n in self.suppressed:
            self.cancel_chest('未记：点位已收或刚撤销')
            return None
        self.chest = None
        self.parts.clear()
        return n,'开箱文字奖励'

    def near_safe(self,fix:Fix|None,under:bool) -> int|None:
        n = self.near_lock(fix,under)
        return n if n in self.safes else None

    def near_lock(self,fix:Fix|None,under:bool) -> int|None:
        return self.lock_candidate(fix,under)[0]

    def lock_candidate(self,fix: Fix | None,under: bool) -> tuple[int | None,str]:
        if under or not fix:
            return None,'不在地面' if under else '缺少定位'
        if fix.score<.60:
            return None,'定位偏弱'
        nearby = sorted((math.hypot(s.x-fix.x,s.y-fix.y),n)
                        for group in (self.safes,self.codes) for n,s in group.items() if not s.underground)
        if not nearby or nearby[0][0]>PROMPT_RADIUS:
            return None,'超出交互范围'
        # 已收的同坐标保险箱也参与排除，以免把同一条提示分给另一只。
        if len(nearby)>1 and nearby[1][0]-nearby[0][0]<4:
            return None,'邻箱距离过近'
        # 本地合并后重叠点只显示一次，仍不能把提示归给某一只。
        num = nearby[0][1]
        return (None,'同坐标多箱') if INFO.get(num,{}).get('ambiguous') else (num,'')

    def cancel_lock(self,reason:str):
        if self.lock:
            self.report(reason,self.lock[0])
            self.lock = self.first_part = None
            self.safe_opening = None
            self.parts.clear()

    def lock_valid(self,now: float,done: Collection[int]) -> bool:
        if not self.lock:
            return False
        key,start = self.lock
        if not 0<=now-start<=(CHEST_WAIT if self.safe_opening else LOCK_WAIT):
            self.cancel_lock('未记：开锁等待超时')
        elif key in done or key in self.suppressed:
            self.cancel_lock('未记：锁箱已收或刚撤销')
        return self.lock is not None

    def isolated_source(self,n: int,fix: Fix) -> bool:
        # 除了点位之间的间距，还要排除站在两者中间、同时进入两个交互范围的情况。
        p = self.spots[n]
        return not any(k!=n and s.underground==p.underground
                       and (math.hypot(s.x-p.x,s.y-p.y)<=12 or math.hypot(s.x-fix.x,s.y-fix.y)<=PROMPT_RADIUS)
                       for k,s in self.reward_sources.items())

    def direct_safe_event(self,n,fix,now,button,loot,rewards,done) -> tuple[int,str] | None:
        # 已解锁的 SF0207 也显示普通开箱提示。附近有其他来源时不靠奖励猜。
        opening = self.safe_opening
        if self.lock and not self.lock_valid(now,done):
            return None
        if opening and (not fix or fix.score<.60):
            # 定位暂失时只用反证取消，不能攒读数、延长等待或落账。
            key = self.lock[0]
            expected = HIGH if key in HIGH_SAFES else STANDARD
            if loot is None or any(v is not None and v!=expected[k] for k,v in loot.items()):
                self.cancel_lock('未记：直接开箱定位中断且数值冲突')
            elif button and any(rewards):
                self.cancel_lock('未记：直接开箱提示与奖励重叠')
            else:
                if loot and self.first_part is None:
                    self.first_part = now
                self.report('等待：直接开箱需恢复可靠定位',key)
            return None
        if (n not in self.safes or n in done or n in self.suppressed or self.chest
                or (self.lock and self.lock[0]!=n) or not self.isolated_source(n,fix)):
            self.cancel_lock('未记：直接开箱位置不唯一或已经离开')
            return None
        if button:
            if loot!={} or any(rewards) or now-self.last_loot<1.5 or self.first_part is not None and opening:
                self.cancel_lock('未记：直接开箱提示与奖励重叠')
                return None
            if not opening or not 0<now-self.lock[1]<=.85:
                self.safe_opening = SafeOpening()
                self.first_part = None
                self.parts.clear()
            else:
                opening.prompts += 1
            self.lock = n,now
            self.report('交互：独立保险箱直接开启，等待新奖励',n)
            return None
        if not opening or opening.prompts<2:
            self.cancel_lock('未记：直接开箱提示不足两帧')
            return None
        if loot=={}:
            return None
        if self.first_part is None:
            self.first_part = now
        error = merge_error(self.parts,loot,now-self.first_part,SAFE_OPEN_WINDOW)
        expected = HIGH if n in HIGH_SAFES else STANDARD
        if error or any(v is not None and v!=expected[k] for k,v in self.parts.items()):
            self.cancel_lock('未记：直接开箱'+(error or '数值与保险箱档位不符'))
            return None
        # 实测首项到第二项相隔约 3.5 秒。重复行不能续期，也不能替代第二种数值。
        if any(v is not None for v in loot.values()):
            if opening.numeric_at is None:
                opening.numeric_at = now
            elif now>opening.numeric_at and sum(v is not None for v in self.parts.values())>=2:
                self.lock = self.safe_opening = None
                self.parts.clear()
                return n,'保险箱直接开启奖励'
        self.report('等待：直接开箱需两帧两项精确数值',n)
        return None

    def safe_event(self,fix,under,now,prompt,text,loot,rewards,done,tier=None) -> tuple[int,str] | None:
        result = text+' '+prompt
        if under or CODE_FAIL.search(result) or NEGATIVE.search(result):
            self.cancel_lock('未记：开锁取消、失败或切换交互')
            return None
        n,reason = self.lock_candidate(fix,under)
        button = bool(CHEST_ACTION.search(prompt))
        if button or self.safe_opening:
            if ((self.lock and not self.safe_opening) or tier is not None
                    or any(rx.search(result) for rx in (POSITIVE,LOCK_ACTION,CODE_ACTION,CODE_RESULT))):
                self.cancel_lock('未记：切换交互或奖励来源冲突')
                return None
            return self.direct_safe_event(n,fix,now,button,loot,rewards,done)
        code = CODE_ACTION.search(prompt) and not (CODE_OPEN.search(result) or CODE_RESULT.search(result))
        safe = LOCK_ACTION.search(prompt) and not (SAFE_OPEN.search(result) or LOCK_RESULT.search(result))
        if self.lock:
            if not self.lock_valid(now,done):
                return None
            key,start = self.lock
            s = self.spots[key]
            distance = math.hypot(s.x-fix.x,s.y-fix.y) if fix and fix.score>=.60 else None
            if n!=key and (n is not None or distance is not None and distance<=PROMPT_RADIUS):
                self.cancel_lock('未记：开锁目标变化或出现邻箱')
                return None
            if distance is not None and distance>12 and now-start>5:
                self.cancel_lock('未记：已远离锁箱')
                return None
            if (code and key in self.safes) or (safe and key in self.codes) or POSITIVE.search(text) and not (
                    SAFE_OPEN.search(text) or CODE_OPEN.search(text)):
                self.cancel_lock('未记：开锁期间出现其他交互或任务结果')
                return None
            if key in self.codes:
                if '保险箱' not in result and (CODE_OPEN.search(result) or CODE_RESULT.search(result)):
                    self.lock = None
                    return key,'密码箱解锁成功'
            elif LOCK_RESULT.search(result) or SAFE_OPEN.search(result):
                self.lock = None
                return key,'保险箱开锁成功'
        if code or safe:
            if n is None:
                if not self.lock:
                    self.report('未记：开锁'+reason)
            elif code and safe or (code and n not in self.codes) or (safe and n not in self.safes):
                self.report('未记：开锁交互与锁箱类型不符',n)
            elif n not in done and n not in self.suppressed:
                if safe and (loot or loot is None or now-self.last_loot<.75 or safe_reward(rewards,n)):
                    self.report('未记：撬锁提示与已有奖励重叠',n)
                    self.cancel_lock('未记：撬锁提示与已有奖励重叠')
                    return None
                if not self.lock:
                    self.chest = self.first_part = None
                    self.parts.clear()
                    self.lock = n,now
                    self.report('交互：等待密码结果' if code else '交互：等待撬锁结果',n)
            return None
        if self.lock and self.lock[0] in self.safes:
            return self.match_safe(self.lock[0],now,loot,rewards)
        return None

    def match_safe(self,key,now,loot,rewards) -> tuple[int,str] | None:
        expected = HIGH if key in HIGH_SAFES else STANDARD
        if not self.collect(loot,now):
            return None
        if any(v is not None and v!=expected[k] for k,v in loot.items()):
            self.cancel_lock('未记：保险箱奖励数值不符')
            return None
        if self.parts==expected or safe_reward(rewards,key):
            self.lock = None
            self.parts.clear()
            return key,'保险箱撬锁奖励'
        if loot:
            self.report('等待：保险箱奖励不完整',key)
        return None

    def titles(self,text:str,names:dict) -> list[str]:
        hits = [name for name in names if name and name in text]
        hits += [name for alias,name in ALIASES.items() if alias in text and name in names and name not in hits]
        if hits:
            return [name for name in hits if not any(name!=k and name in k for k in hits)]
        body = POSITIVE.sub(' ',text)
        if len(body.strip())<3:
            return []
        candidates = {name for name in names if len(name)>=4 and fuzzy_name(name).search(body)}
        candidates.update(name for alias,name in ALIASES.items() if name in names and len(alias)>=4
                          and fuzzy_name(alias).search(body))
        return list(candidates)

    def tracking(self,lines:list[str],now:float,done:set[int]):
        text = clean(''.join(lines))
        names = self.titles(text,self.missions)
        title = self.missions[names[0]] if len(names)==1 else None
        goal = objective(text,title) if text and len(names)<=1 else None
        if not goal and title:
            goal = (title,None)
        # 切换任务或同时读到两个标题时，旧攻略不能沿用遮挡宽限期。
        kinds = [kind for kind in ('差事','轶闻') if kind in text]
        if len(names)>1 or (goal and kinds and kinds!=[QUESTS[goal[0]]['kind']]):
            self.current = self.step = self.last_goal = None
            return
        if goal and self.current!=goal[0]:
            self.current = self.step = None
        if goal and goal==self.last_goal and goal[0] not in done:
            self.current,self.step = goal
            self.seen = now
        elif now-self.seen>5 or self.current in done:
            self.current = self.step = None
        self.last_goal = goal

    def identify(self,lines:list[str],fix:Fix|None,under:bool) -> int|None:
        text = clean(''.join(lines))
        puzzle = PUZZLE_BANNERS.get(text)
        if not (puzzle or POSITIVE.search(text) or SAFE_OPEN.search(text) or CODE_OPEN.search(text)):
            return None
        def reject(reason: str) -> None:
            self.report('未记：完成提示'+reason)
        if re.search(r'\d+\s*[/／]\s*\d+', ''.join(lines)):
            return reject('含进度分数')
        if NEGATIVE.search(text) or CODE_FAIL.search(text):
            return reject('含否定或阶段字样')
        if SAFE_OPEN.search(text) or CODE_OPEN.search(text):
            n,reason = self.lock_candidate(fix,under)
            if n is None:
                return reject('锁箱'+reason)
            group = self.safes if SAFE_OPEN.search(text) else self.codes
            return n if n in group else reject('锁箱类型不符')
        if puzzle and puzzle not in self.names:
            return reject('没有对应机关')
        names = [puzzle] if puzzle else self.titles(text,self.names)
        if len(names)!=1:
            return reject('匹配多个名称' if names else '未匹配名称')
        ids = self.names[names[0]]
        s = self.spots[ids[0]]
        if s.category in ('差事','轶闻'):
            if not re.search(r'(任务|轶闻|差事|委托)已?完成|已完成',text) or '挑战' in text:
                return reject('与任务类型不符')
            return ids[0] if len(ids)==1 else reject('对应多个同名任务')
        if not fix or fix.score<.55:
            return reject('缺少定位' if not fix else '定位偏弱')
        if s.category=='流言':
            if '流言' not in text:
                return reject('缺少流言标识')
            hits = [n for n in ids if not under and close_enough(n,fix,0)]
            return hits[0] if len(hits)==1 else reject('流言区域重叠' if hits else '不在流言区域')
        if s.category=='密码箱':
            return reject('缺少密码箱解锁结果')
        if not puzzle and not re.search('挑战成功|挑战完成|解谜完成|已完成|委托完成|清剿完成|修复成功',text):
            verbs = {'关闭故障电网':'已关闭','重启极锥':'已重启','古迹修复':'已修复',
                     '校准故障灯具':'已校准','重现街景':'已复原'}
            if verbs.get(s.name,'#') not in text:
                return reject('缺少对应成功字样')
        # 同名点都参与比较，已记过的邻点也不能排除。
        ranking = sorted((math.hypot(p.x-fix.x,p.y-fix.y),n) for n in ids
                         if (p:=self.spots[n]).underground==under)
        if not ranking or ranking[0][0]>15:
            return reject('超出点位范围' if ranking else '楼层不符')
        if len(ranking)>1 and ranking[1][0]-ranking[0][0]<7:
            return reject('同名邻点距离过近')
        return ranking[0][1]

    def reward_ids(self,fix: Fix | None) -> tuple[int,...]:
        # 只扩大观察范围。位置偏弱时需要两次近距离定位以及匹配档位的五行奖励。
        if not fix or fix.score<.45:
            return ()
        if fix.score>=.60:
            return self.near_chests(fix,False)
        return tuple(n for n,s in self.chests.items() if math.hypot(s.x-fix.x,s.y-fix.y)<=6)

    def neighbors(self,n: int) -> set[str]:
        # 已收点也参与排歧。
        if n not in self.nearby:
            s = self.chests[n]
            self.nearby[n] = {p.category for group in (self.chests,self.safes,self.codes)
                              for k,p in group.items() if k!=n and not p.underground
                              and math.hypot(p.x-s.x,p.y-s.y)<=12}
        return self.nearby[n]

    def matching_chests(self,ids: tuple[int,...],tier: int | None,loot: dict[str,int | None]) -> list[int]:
        return [n for n in ids if tier in (None,CHESTS.index(self.chests[n].category))
                and not conflicting_loot(loot,self.chests[n].category)]

    def unique_chest(self,n: int,ids: tuple[int,...],now: float) -> bool:
        category = self.chests[n].category
        if category=='精工' and '保险箱' in self.neighbors(n):
            return False
        recent = {k for k,t in self.prompts.items() if 0<=now-t<=CHEST_WAIT+MERGE_WINDOW}
        return category not in self.neighbors(n) and not any(
            k!=n and self.chests[k].category==category for k in recent.union(ids))

    def reward_watch(self,fix: Fix | None,now: float) -> ChestWatch | None:
        ids = self.reward_ids(fix)
        w = self.watch
        if any(self.neighbors(n) & {'保险箱','密码箱'} for n in ids):
            return None
        basics = [self.chests[n] for n in (ids or (w.ids if w else ())) if self.chests[n].category=='基础']
        if fix and basics:
            if any(s.category=='邮筒' and not s.underground and math.hypot(s.x-fix.x,s.y-fix.y)<=PROMPT_RADIUS
                   for s in self.street.values()):
                return None
            # 节庆箱与基础箱同档，只避开被动归属，保留地面明确交互。
            if any(math.hypot(s.x-fix.x,s.y-fix.y)<=PROMPT_RADIUS or math.hypot(s.x-b.x,s.y-b.y)<=12
                   for s in self.festivals.values() for b in basics):
                return None
        if w and (w.distant or now-w.last>.95 or not ids) and self.follow_reward(w,fix,now):
            w.distant = True
            return w
        gap = MERGE_WINDOW if w and w.started is not None and w.ids==ids else .95
        if w and (w.distant or not 0 < now-w.last <= gap):
            w = None
        if (w and ids!=w.ids and w.clean>=2 and now-w.near<=RUN_WAIT
                and not set(ids).difference(w.ids)):
            if not fix:
                return w
            distance = max(math.hypot(fix.x-self.chests[n].x,fix.y-self.chests[n].y) for n in w.ids)
            moving = (not ids and w.started is not None and now-w.started<=MERGE_WINDOW
                      and w.previous and math.hypot(fix.x-w.previous.x,fix.y-w.previous.y)<=12)
            if distance<=(24 if moving else 16):
                return w
        if not ids:
            return None
        if not w or ids!=w.ids:
            w = ChestWatch(ids,now,now)
        elif len(ids)>1 and w.started is None and w.previous:
            # 多箱重叠时，刚走进另一只箱的原 6px 范围，不能借用上一只箱的空栏。
            if any(math.hypot(s.x-fix.x,s.y-fix.y)<=6<math.hypot(s.x-w.previous.x,s.y-w.previous.y)
                   for s in (self.chests[n] for n in ids)):
                w.clean = 0
        w.near = now
        s = self.chests[ids[0]]
        if w.started is None and fix.score>=.65 and math.hypot(fix.x-s.x,fix.y-s.y)<=4:
            w.strong_at = now
        return w

    def follow_reward(self,w: ChestWatch,fix: Fix | None,now: float) -> bool:
        # 只续接离开前已锁定的独立宝箱。文字处理慢时用期间的小地图轨迹核对。
        if (not fix or w.clean<2 or len(w.ids)!=1 or w.strong_at is None or now<=w.last
                or self.neighbors(w.ids[0]) or self.crossed(w.ids,w.strong_at,now)):
            return False
        s = self.chests[w.ids[0]]
        distance = math.hypot(fix.x-s.x,fix.y-s.y)
        first = w.started if w.started is not None else now
        if distance>RUN_RADIUS or first-w.strong_at>RUN_WAIT or now-first>MERGE_WINDOW:
            return False
        if not w.distant and distance<=16 and first-w.strong_at<=1.2 and now-w.last<=.95:
            return False
        return self.running(w.strong_at,now)

    def late_chest(self,regions,fix: Fix,at: float,now: float,tier: int | None) -> int | None:
        # 慢帧只能复核先前锁定的箱子，不能触发新交互、任务或邻箱。
        w = self.watch
        if (now-at>=3 or len(regions)!=4 or any(regions[1]) or any(regions[3])
                or self.lock or self.last_event or not w or w.clean<2 or w.strong_at is None
                or len(w.ids)!=1 or at<=w.last or at-w.strong_at>RUN_WAIT):
            return None
        n = w.ids[0]
        s = self.chests[n]
        if (fix.score<.60 or math.hypot(fix.x-s.x,fix.y-s.y)>RUN_RADIUS
                or n in self.suppressed or self.neighbors(n) or not self.unique_chest(n,w.ids,now)
                or self.crossed(w.ids,w.strong_at,now) or not self.running(w.strong_at,now,allow_still=True)):
            return None
        loot = chest_loot(regions[2])
        if (loot!=CHEST_LOOT[self.chests[n].category] or not self.matching_chests(w.ids,tier,loot)
                or not self.matching_chests(w.ids,w.tier,w.parts)):
            return None
        # 纯文字必须已经完整读到过一次；单帧还需对应档位的图像或明确开箱提示。
        if w.started is not None and at-w.started>MERGE_WINDOW:
            return None
        if w.verified:
            return n
        if tier is not None or (self.chest and self.chest[0]==w.ids and 0<at-self.chest[1]<=RUN_WAIT):
            return n
        return None

    def reward_event(self,fix,now,loot,tier,done,rewards,effect) -> tuple[int,str] | None:
        # 书签等附加行可能比货币先出现，不能把已有数量当作空栏累计。
        blank = loot=={} and tier is None and not any(QUANTITY.search(row) for row in rewards)
        w = self.reward_watch(fix,now)
        self.watch = None
        if not w or (self.chest and set(self.chest[0])!=set(w.ids)):
            return None
        ids = w.ids
        if all(n in done or n in self.suppressed for n in ids):
            return None
        w.last = now
        w.previous = fix
        if blank:
            if w.started is None:
                if now-self.last_loot>1.2:
                    w.clean = min(w.clean+1,2)
                self.watch = w
            return None
        if w.started is None:
            w.started = now
        if w.clean<2:
            if self.chest:
                return None
            error = '空奖励栏不足两帧'
        elif tier is not None and w.tier not in (None,tier):
            error = '图像档位冲突'
        else:
            error = merge_error(w.parts,loot,now-w.started)
        if error:
            if not self.same_reward(ids,now,loot,tier):
                self.recent = None
            self.report('未记：右侧'+error,*ids)
            return None
        if tier is not None:
            w.tier = tier
            w.images += 1
        hits = self.matching_chests(ids,w.tier,w.parts)
        self.remember(ids,w.started,done,w.tier,w.parts)
        if not hits:
            self.report('未记：图像与候选档位冲突' if not self.matching_chests(ids,w.tier,{})
                        else '未记：奖励数值与候选档位不符',*ids)
            return None
        if len(hits)==1:
            n = hits[0]
            if n in done or n in self.suppressed or not self.unique_chest(n,ids,now):
                self.report('未记：同档邻箱、已收或刚撤销',*ids)
                return None
            if self.reward_verified(w,n,loot,rewards,effect):
                return n,'开箱动画和新奖励' if effect else '右侧新奖励复核'
        if len(hits)>1:
            self.report('等待：新奖励尚不能区分邻箱',*ids)
        elif w.verified:
            self.report('等待：完整数值待下一帧复核',*ids)
        elif w.strong_at is None and w.tier is None:
            self.report('等待：缺少近距离可靠定位或图像档位',*ids)
        else:
            self.report('等待：新奖励缺少完整数值或图像复核',*ids)
        self.watch = w
        return None

    def reward_verified(self,w: ChestWatch,n: int,loot,rewards,effect: bool) -> bool:
        category = self.chests[n].category
        numbers = sum(v is not None for v in w.parts.values())
        if w.distant and w.parts!=CHEST_LOOT[category]:
            return False
        # 珍藏箱与部分任务都给 20 晶体。文字参与判断时必须凑齐三项，不推断总行数。
        if category=='珍藏' and w.parts and w.parts!=PRECIOUS:
            return False
        if len(w.ids)>1 or self.neighbors(n) & set(CHESTS):
            # 邻箱必须图文相符，单靠动画、连续图像或不完整文字不猜。
            return w.tier is not None and numbers>=1 and (numbers>=2 or w.images>=2)
        if w.images:
            return w.images>=2 or numbers>0 or effect
        if w.strong_at is None or (not w.distant and w.started-w.strong_at>1.2):
            return False
        if category=='基础' and not w.extra_rows:
            w.extra_rows = sum(bool(re.search(r'[×✕xX]\s*2\s*$',line)) for line in rewards)==2
            if not w.extra_rows:
                return False
        # 纯文字需要三个完整数值，且下一帧仍能读到相符的数字。
        if w.parts==CHEST_LOOT[category]:
            # 本帧已通过合流冲突检查，珍藏箱不需要在一帧内再读齐三行。
            if w.verified and any(v is not None for v in loot.values()):
                return True
            w.verified = True
        return False

    def near_festival(self,fix: Fix | None,under: bool) -> int | None:
        if under or not fix or fix.score<.60:
            return None
        w = self.festival_watch
        for n,s in self.festivals.items():
            radius = FESTIVAL_FOLLOW if w and w.num==n and w.paid is not None else FESTIVAL_APPROACH
            if math.hypot(s.x-fix.x,s.y-fix.y)<=radius:
                return n
        return None

    def festival_path(self,w: StreetWatch,fix: Fix,now: float) -> bool:
        center = self.festivals[w.num]
        path = [p.fix for p in self.positions if w.last<p.at<now and p.fix]+[fix]
        if any(math.hypot(p.x-center.x,p.y-center.y)>FESTIVAL_FOLLOW for p in path):
            return False
        for n,s in self.reward_sources.items():
            if n==w.num or s.underground:
                continue
            d = math.hypot(s.x-center.x,s.y-center.y)
            if d<=12:
                # 同档近邻即使已记也不猜。SK0702 旁的精工箱及机关可按档位区分。
                if s.category in ('基础','邮筒','节庆箱'):
                    return False
            elif d<=FESTIVAL_FOLLOW+PROMPT_RADIUS and any(
                    math.hypot(s.x-p.x,s.y-p.y)<=PROMPT_RADIUS for p in path):
                return False
        return True

    def festival_event(self,fix: Fix | None,under: bool,now: float,done: Collection[int],rewards: list[str],
                       loot: dict[str,int | None] | None,other: str,tier: int | None,banner: list[str]) -> tuple[int,str] | None:
        n = self.near_festival(fix,under)
        w,self.festival_watch = self.festival_watch,None
        if (n is None or n in done or n in self.suppressed or self.chest or self.lock or self.last_event
                or tier not in (None,0) or loot is None
                or any(rx.search(other) for rx in (POSITIVE,NEGATIVE,CHEST_ACTION,LOCK_ACTION,CODE_ACTION,CODE_FAIL))):
            return None
        if not w or w.num!=n:
            w = StreetWatch(n,now)
        if w.clean and not self.running(w.last,now,allow_still=True):
            return None
        # 空栏只证明奖励还没出现，开始读数后才检查归属和飞过的沿途点位。
        if w.paid is None and not loot and tier is None and not any(QUANTITY.search(row) for row in rewards):
            if now-self.last_loot>1.2:
                w.last,w.clean = now,min(2,w.clean+1)
                self.festival_watch = w
            return None
        if not self.festival_path(w,fix,now):
            return None
        w.last = now
        if (loot.get('声望') is None and sum(bool(DOUBLE.search(row)) for row in rewards)==2
                and (gain:=reputation_gain(banner)) is not None):
            loot = {**loot,'声望':gain}
        numeric = any(v is not None for v in loot.values())
        if w.paid is None:
            s = self.festivals[n]
            if w.clean<2 or (not numeric and tier is None) or math.hypot(s.x-fix.x,s.y-fix.y)>PROMPT_RADIUS:
                return None
            w.paid = now
        if conflicting_loot(loot,'基础') or merge_error(w.parts,loot,now-w.paid,MAIL_WINDOW):
            return None
        w.basic_image |= tier==0
        w.reads += int(numeric)
        if w.reads>=2 and (w.parts==BASIC or w.basic_image and sum(v is not None for v in w.parts.values())>=2):
            return n,'节庆宝箱奖励'
        self.festival_watch = w
        return None

    def near_street(self,fix: Fix | None,under: bool,*,approach: bool = False) -> int | None:
        if not fix or fix.score<.45:
            return None
        # 已记过的邻点也参与排歧，不能把旧奖励分给旁边的未收点。
        radius = PACKAGE_APPROACH if approach else 10
        near = [(n,d) for n,s in self.street.items()
                if s.underground==under and (d:=math.hypot(s.x-fix.x,s.y-fix.y))<=radius]
        if len(near)!=1:
            return None
        n,d = near[0]
        if INFO.get(n,{}).get('ambiguous'):
            return None
        if approach:
            return n if not under and self.street[n].category=='包裹' and fix.score>=.60 and d>PROMPT_RADIUS else None
        if self.street[n].category=='包裹':
            return n if (d<=6 and fix.score>=.55) or (d<=PROMPT_RADIUS and fix.score>=.60) else None
        # 邮筒与基础箱的奖励相同。交互范围重叠时不按距离猜。
        if d>(PROMPT_RADIUS if fix.score>=.65 else 6) or not self.isolated_source(n,fix):
            return None
        return n

    def package_path(self,w: StreetWatch,fix: Fix | None,now: float,*,moving: bool=True) -> bool:
        # 等动画期间也要保留连续的跑动轨迹，途中经过第二个收集点时放弃归属。
        p = self.street[w.num]
        if (p.category!='包裹' or w.misses or p.underground or not fix or fix.score<.60
                or math.hypot(fix.x-p.x,fix.y-p.y)>32 or not self.running(w.last,now,allow_still=not moving)):
            return False
        return self.single_package_path(w,fix,now,32)

    def single_package_path(self,w: StreetWatch,fix: Fix,now: float,radius: int) -> bool:
        # 两次读字的位置可能相同，中间的小地图却已经经过邻点。遮挡宽限仍由 hold_street 控制。
        p = self.street[w.num]
        path = [pos.fix for pos in self.positions if w.last<pos.at<=now and pos.fix]
        path.append(fix)
        if any(math.hypot(point.x-p.x,point.y-p.y)>radius for point in path):
            return False
        return not any(n!=w.num and s.underground==p.underground and math.hypot(s.x-p.x,s.y-p.y)<=radius+10
                       and any(math.hypot(point.x-s.x,point.y-s.y)<=10 for point in path)
                       for n,s in self.street.items())

    def entered_package(self,entry: StreetWatch | None,n: int,fix: Fix,now: float) -> bool:
        # 奖励恰好出现在进圈的第一张文字帧时，必须有更早的小地图帧确认已经进圈。
        if not entry or entry.num!=n or not 0<now-entry.last<=STREET_GRACE:
            return False
        if (fix.score<.60 or not self.running(entry.last,now,allow_still=True)
                or not self.single_package_path(entry,fix,now,PACKAGE_APPROACH)):
            return False
        # 本次截取文字前刚更新的小地图不能当作上一次进圈证据。
        return any(entry.last<pos.at<=now-.05 and self.near_street(pos.fix,False)==n for pos in self.positions)

    def hold_street(self,w: StreetWatch,fix: Fix | None,now: float) -> None:
        # 只保留已有证据，不累计空栏、读数或刷新奖励起点。
        p = self.street[w.num]
        kind = '邮筒' if p.category=='邮筒' else '包裹'
        if w.misses>=(3 if w.reads else 1) or not 0<now-w.last<=w.grace(fix):
            self.report(f'未记：{kind}遮挡持续过久',w.num)
            return
        if fix:
            drift = 1 if w.reads and fix.score>=.65 else 0
            if math.hypot(p.x-fix.x,p.y-fix.y)>PROMPT_RADIUS+drift:
                self.report(f'未记：已离开{kind}范围',w.num)
                return
            if kind=='邮筒' and not self.isolated_source(w.num,fix):
                self.report('未记：邮筒交互范围出现其他奖励来源',w.num)
                return
            if any(n!=w.num and s.underground==p.underground and math.hypot(s.x-fix.x,s.y-fix.y)<=10
                   for n,s in self.street.items()):
                self.report(f'未记：{kind}附近出现其他收集点',w.num)
                return
        w.misses += 1
        self.street_watch = w
        reason = '定位中断' if not fix else '定位偏弱' if fix.score<.45 else '短暂遮挡或偏移'
        self.report(f'等待：{kind}{reason}，保留上次读数',w.num)

    def mailbox_event(self,w: StreetWatch,fix: Fix | None,now: float,rewards: list[str],
                      loot: dict[str,int | None],located: bool) -> tuple[int,str] | None:
        if conflicting_loot(loot,'基础'):
            self.report('未记：邮筒奖励数值与基础档不符',w.num)
            return None
        if w.paid is not None and now-w.paid>MAIL_WINDOW:
            self.report('未记：邮筒奖励合流超时',w.num)
            return None
        if not loot and w.paid is None and any(QUANTITY.search(row) for row in rewards):
            if w.clean<2 or not all(DOUBLE.search(row) for row in rewards):
                self.report('未记：邮筒已有其他物品奖励',w.num)
                return None
            w.paid = now
        if not located or (not loot and w.paid is not None):
            self.hold_street(w,fix,now)
            return None
        w.last,w.misses = now,0
        if not loot:
            if now-self.last_loot>1.5 and now-self.last_package>4:
                w.clean = min(2,w.clean+1)
            self.street_watch = w
            self.report('等待：邮筒奖励栏为空' if not rewards else '等待：邮筒奖励栏未读出有效行',w.num)
            return None
        if w.clean<2:
            self.report('未记：邮筒空奖励栏不足两帧',w.num)
            return None
        if w.paid is None:
            w.paid = now
        error = merge_error(w.parts,loot,now-w.paid,MAIL_WINDOW)
        if error:
            self.report('未记：邮筒'+error,w.num)
            return None
        w.reads += int(any(value is not None for value in loot.values()))
        if w.reads>=2 and w.parts==BASIC:
            return w.num,'邮筒附近两帧新奖励'
        self.report('等待：邮筒数字不足两帧' if w.reads<2 else '等待：邮筒缺少完整数值',w.num)
        self.street_watch = w
        return None

    def valid_street_watch(self,w: StreetWatch,fix: Fix | None,under: bool,now: float,done: Collection[int]) -> bool:
        point = self.street[w.num]
        if point.underground!=under or w.num in done or w.num in self.suppressed:
            return False
        elapsed = now-w.last
        if w.misses and elapsed>w.grace(fix):
            self.report('未记：街头收集遮挡后定位恢复超时',w.num)
            return False
        if 0<elapsed<=(MAIL_WINDOW if w.paid is not None else STREET_WINDOW):
            return True
        if point.category=='包裹':
            # 只让连续定位覆盖的拾取动画等到跑动窗口上限，过期的文字结果仍由 late_street 拒绝。
            if w.clean and STREET_WINDOW<elapsed<=RUN_WAIT and self.package_path(w,fix,now,moving=False):
                return True
            reason = '包裹等待奖励超时' if elapsed>RUN_WAIT else '包裹等待期间定位不连续或经过邻点'
        else:
            reason = '邮筒奖励合流超时' if w.paid is not None else '街头收集定位间隔超时'
        self.report('未记：'+reason,w.num)
        return False

    def reject_package(self,n: int | None,now: float,rewards: list[str]) -> bool:
        # 淡出时任务前缀或第二位数可能先消失，不能让下一帧把旧提示认成新拾取。
        if not rewards or not re.search(PACKAGE_NAME,clean(''.join(rewards))):
            return False
        reason = package_conflict(rewards)
        if not reason:
            return False
        self.last_package = now
        if n is not None and self.street[n].category=='包裹':
            self.report('未记：'+reason,n)
        return True

    def street_event(self,fix,under,now,done,rewards,loot,other,tier,banner) -> tuple[int,str] | None:
        w,self.street_watch = self.street_watch,None
        entry,self.package_entry = self.package_entry,None
        package = package_reward(rewards)
        fresh = now-self.last_package>4
        n = self.near_street(fix,under)
        if package:
            self.last_package = now
        elif self.reject_package(n,now,rewards):
            return None
        if not w and n is None:
            if (not rewards and not other and tier is None and fresh and now-self.last_loot>1.5
                    and not (self.lock or self.chest or self.last_event)):
                ahead = self.near_street(fix,under,approach=True)
                if ahead is not None and ahead not in done and ahead not in self.suppressed:
                    self.package_entry = StreetWatch(ahead,now)
            if package and fresh:
                if not fix or fix.score<.55:
                    self.report('未记：包裹奖励弹出时定位偏弱' if fix else '未记：包裹奖励弹出时缺少定位')
                else:
                    self.report('未记：包裹奖励弹出前没有唯一近点')
            return None
        if (self.chest or self.lock or self.last_event or tier is not None or loot is None
                or any(rx.search(other) for rx in (POSITIVE,NEGATIVE,CHEST_ACTION,LOCK_ACTION,CODE_ACTION,CODE_FAIL))):
            if w:
                self.report('未记：街头收集奖励数值冲突' if loot is None else '未记：街头收集出现其他交互或结果',w.num)
            return None
        if w and not self.valid_street_watch(w,fix,under,now,done):
            w = None
        if n is None and w:
            return self.street_departure(w,fix,now,rewards,loot,package,fresh)
        if n is None or n in done or n in self.suppressed:
            return None
        mailbox = self.street[n].category=='邮筒'
        if not w or w.num!=n:
            if w:
                self.report('未记：街头收集目标变化',w.num)
            w = StreetWatch(n,now)
            self.report('扫描：附近有邮筒' if mailbox else '扫描：附近有迷失包裹',n)
        if mailbox:
            if package:
                self.report('未记：邮筒附近出现包裹奖励',n)
                return None
            if (loot.get('晶体') and loot.get('盎司') and loot.get('声望') is None
                    and sum(bool(DOUBLE.search(row)) for row in rewards)==2
                    and (gain:=reputation_gain(banner)) is not None):
                loot = {**loot,'声望':gain}
            return self.mailbox_event(w,fix,now,rewards,loot,True)
        if loot:
            self.report('未记：包裹附近出现其他奖励',n)
        elif package:
            if fresh and w.clean and not self.single_package_path(w,fix,now,PACKAGE_APPROACH):
                self.report('未记：包裹拾取前离开近点或经过邻点',n)
                return None
            if fresh and (w.clean or self.entered_package(entry,n,fix,now)):
                return n,'迷失包裹拾取奖励'
            self.report('未记：包裹奖励已存在' if not fresh else '未记：缺少拾取前定位',n)
        elif now-self.last_loot>1.5 and fresh:
            w.last,w.clean,w.misses = now,1,0
            self.street_watch = w
            self.report('等待：包裹奖励栏未读出拾取字样' if rewards else '等待：包裹奖励栏为空',n)
        return None

    def street_departure(self,w: StreetWatch,fix: Fix | None,now: float,rewards: list[str],
                         loot,package: bool,fresh: bool) -> tuple[int,str] | None:
        p = self.street[w.num]
        if p.category=='邮筒':
            if not package:
                return self.mailbox_event(w,fix,now,rewards,loot,False)
            reason = '邮筒附近出现包裹奖励'
        elif loot:
            reason = '包裹附近出现其他奖励'
        elif not fix or fix.score<.60:
            if not package:
                self.hold_street(w,fix,now)
                return None
            reason = '包裹奖励弹出时缺少定位' if not fix else '包裹奖励弹出时定位偏弱'
        elif math.hypot(fix.x-p.x,fix.y-p.y)>32:
            reason = '已离开包裹范围'
        elif w.clean and self.package_path(w,fix,now,moving=package):
            if package and fresh:
                return w.num,'迷失包裹拾取奖励'
            self.street_watch = w
            return None
        else:
            reason = '包裹跑动轨迹中断或经过邻点'
        self.report('未记：'+reason,w.num)
        return None

    def late_street(self,regions,fix: Fix,current: Fix | None,at: float,now: float,done) -> tuple[int,str] | None:
        # 慢帧只续接原来的街头收集点，不能启动新识别或确认任务。
        w = self.street_watch
        if not w or not w.clean:
            return None
        if now-at>STREET_WINDOW or not 0<at-w.last<=STREET_WINDOW:
            self.report('未记：街头收集识别超时',w.num)
            self.street_watch = None
            return None
        if ((self.near_street(current,False)!=w.num and not self.package_path(w,current,now))
                or (self.near_street(fix,False)!=w.num and not self.package_path(w,fix,at))):
            self.report('未记：街头收集识别期间位置变化',w.num)
            self.street_watch = None
            return None
        rewards = regions[2]
        other = clean(''.join(regions[1]))
        if len(regions)>3:
            other += clean(''.join(regions[3]))
        loot = chest_loot(rewards)
        event = self.street_event(fix,False,at,done,rewards,loot,other,None,regions[1])
        if loot or loot is None:
            self.last_loot = at
        return event

    def near_puzzle(self,name: str | None,fix: Fix | None,under: bool,*,holding: bool=False) -> int | None:
        if not fix or fix.score<(.55 if holding else .60):
            return None
        candidates = self.puzzles if name is None else self.names.get(name,())
        ids = [n for n in candidates if (s:=self.spots[n]).underground==under
               and math.hypot(s.x-fix.x,s.y-fix.y)<=12]
        return ids[0] if len(ids)==1 else None

    def scene_clear(self,n: int,fix: Fix) -> bool:
        # SS0602 距珍藏箱约 12 像素。按玩家实际位置排除箱子交互区，已收邻箱也算。
        spot = self.spots[n]
        for k,p in self.reward_sources.items():
            if k==n or p.underground!=spot.underground:
                continue
            if p.category in ('精工','保险箱','密码箱','解谜') and math.hypot(p.x-spot.x,p.y-spot.y)<=18:
                return False
            if p.category in (*CHESTS,'节庆箱','保险箱','密码箱','邮筒') and math.hypot(p.x-fix.x,p.y-fix.y)<=6:
                return False
        return True

    def scene_event(self,tasks,banner,rewards,fix,under,now,done,other,tier,effect,loot) -> tuple[int,str] | None:
        w,self.scene = self.scene,None
        n = self.near_puzzle(None,fix,under,holding=bool(w and w.clean>=2))
        if (n is None or n in done or n in self.suppressed or loot is None or self.chest or self.lock
                or self.last_event or effect or tier not in (None,1,2)
                or any(rx.search(other) for rx in (NEGATIVE,POSITIVE,CHEST_ACTION,LOCK_ACTION,CODE_ACTION,CODE_FAIL))):
            return None
        name = self.puzzles[n]
        titles = [clean(line).lstrip('0123456789') for line in tasks]
        # 漏一字只匹配独立标题。ONNX 偶尔把完整标题和紧跟的操作说明并成一行。
        active = any(row in PUZZLE_TITLES[name] or row.startswith((name+'移动菲涅尔',name+'使用液银操控'))
                     for row in titles)
        if not (active or w) or not self.scene_clear(n,fix) or (w and self.crossed((),w.seen,now)):
            return None
        if fix.score<.60:
            # 抖动时只保留同一目标，不新建、不计消失帧、不刷新计时。
            if w and n==w.num and w.weak<2:
                w.weak += 1
                self.scene = w
            return None
        if not w or w.num!=n or (w.paid is None and now-w.seen>7):
            w = SceneWatch(n,now)
        w.weak = 0
        if (gain:=reputation_gain(banner)) is not None and loot.get('声望') is None:
            loot = {**loot,'声望':gain}
        book = any(re.search('万物研究|蓝钢书|镀金书|书签|进阶篇|拓展篇',clean(row)) for row in rewards)
        double = any(DOUBLE.search(row) for row in rewards)
        if not loot and not book and not double and tier is None and w.paid is None:
            if active and now-self.last_loot>1.2:
                w.clean = w.clean+1 if now-w.seen<=1.6 else 1
                w.seen = now
                if w.clean==2:
                    self.report(f'扫描：已确认{name}目标',n)
            if w.clean:
                self.scene = w
            return None
        if w.clean<2 or (tier is not None and w.tier not in (None,tier)):
            return None
        if tier is not None:
            w.tier = tier
        if w.paid is None:
            w.paid = now
        if now-w.paid>4 or not merge_loot(w.parts,loot):
            return None
        if not any(w.tier in (None,i) and not conflicting_loot(w.parts,CHESTS[i]) for i in (1,2)):
            return None
        w.book |= book
        w.double |= double
        # 奖励先出现，打勾的标题随后才淡出。残字不能当成消失。
        if active or any(name[:-1] in row or name[1:] in row for row in titles):
            w.missing = 0
        elif rewards and (loot or book or double):
            w.missing += 1
        if (w.missing>=2 and w.book and w.double
                and sum(v is not None for v in w.parts.values())>=2):
            return n,name+'目标消失和新奖励'
        self.scene = w
        return None

    def wall_event(self,tasks,rewards,fix,under,now,done,other,tier) -> tuple[int,str] | None:
        # WG1102 通关没有完成横幅。只在连续看清小游戏目标后核对新奖励。
        prior,self.wall = self.wall,None
        task = clean(''.join(tasks))
        active = '移动小球到指定位置' in task and ('墙壁上的游戏' in task or '墙擘上的游戏' in task)
        if (not (active or prior) or not fix or fix.score<.60 or self.chest or self.lock
                or self.last_event or tier not in (None,1) or CODE_FAIL.search(task+other)
                or NEGATIVE.search(other) or POSITIVE.search(other) or CHEST_ACTION.search(other)):
            return None
        n = self.near_puzzle('墙壁上的游戏',fix,under)
        if n is None or n in done or n in self.suppressed:
            return None
        loot = chest_loot([row.replace('产望','声望') for row in rewards])
        if active and loot=={}:
            if tier is None and now-self.last_loot>1.2:
                count = prior[2] if prior and prior[0]==n and 0<now-prior[1]<=1.6 else 0
                self.wall = n,now,count+1,now+4.
            return None
        if not prior or prior[0]!=n or prior[2]<2 or not prior[1]<now<=prior[3]:
            return None
        if not rewards:
            self.wall = prior
            return None
        # 和精工箱同档。附近有宝箱、锁箱或邮筒时不靠奖励猜来源。
        s = self.spots[n]
        if any(p.underground==under and p.category in (*CHESTS,'节庆箱','保险箱','密码箱','邮筒')
               and math.hypot(p.x-s.x,p.y-s.y)<=18 for p in self.spots.values()):
            return None
        if not active and loot==STANDARD and any(DOUBLE.search(row) for row in rewards):
            return n,'墙壁游戏目标消失和新奖励'
        # 奖励淡入可能和操作提示重叠，×10 也可能只剩 0。只等下一帧读全，不拼数、不续期。
        if (loot and any(v==STANDARD[k] for k,v in loot.items())
                and all(v in (None,0,STANDARD[k]) for k,v in loot.items())):
            self.wall = n,prior[1],prior[2],min(prior[3],now+1.2)
        return None

    def missing_prompt(self,fix: Fix,done: set[int],prompt: str) -> None:
        n = self.near_lock(fix,False)
        reason = '交互字样未匹配' if prompt else '交互栏未读出'
        if n is not None and n not in done and n not in self.suppressed:
            self.report('等待：锁箱'+reason,n)
        else:
            ids = tuple(k for k in self.near_chests(fix,False) if k not in done and k not in self.suppressed)
            if ids:
                self.report('等待：宝箱'+reason,*ids)

    def feed(self,regions,fix,under,now,done,tier=None,effect=False) -> tuple[int,str]|None:
        tasks,banner,rewards = regions[:3]
        prompt = clean(''.join(regions[3])) if len(regions)>3 else ''
        text = clean(''.join(banner))
        loot = chest_loot(rewards)
        # 走远后可能只剩奖励栏，仍要用新出现的冲突数值取消旧补记。
        if self.recent and (loot is None or not self.matching_chests((self.recent.num,),tier,loot)):
            self.recent = None
        if now<self.last_time:
            self.reset()
        elif now-self.last_time>1.6:
            self.last_goal = self.last_event = None
            self.task_rewards.clear()
        self.last_time = now
        if not under:
            self.check_path(fix,now)
            if (fix and len(regions)>3 and not self.lock and not self.chest and not text and loot=={}
                    and tier is None and not any(rx.search(prompt) for rx in (CHEST_ACTION,LOCK_ACTION,CODE_ACTION))):
                self.missing_prompt(fix,done,prompt)
        fallback = None
        other = ('解谜完成' if text in PUZZLE_BANNERS else text)+prompt
        street = self.street_event(fix,under,now,done,rewards,loot,other,tier,banner)
        festival = self.festival_event(fix,under,now,done,rewards,loot,other,tier,banner)
        wall = self.wall_event(tasks,rewards,fix,under,now,done,other,tier)
        scene = self.scene_event(tasks,banner,rewards,fix,under,now,done,other,tier,effect,loot)
        # 刚越过交互半径的帧可能只采到三区，仍可接续已观察到的空栏。
        if ((len(regions)>3 or self.watch and self.watch.clean>=2) and not under and not self.lock and not self.last_event
                and not (CHEST_ACTION.search(prompt) and (loot!={} or tier is not None))
                and not (CODE_ACTION.search(other) or LOCK_ACTION.search(other) or CODE_FAIL.search(other)
                         or CODE_RESULT.search(other) or NEGATIVE.search(other) or POSITIVE.search(other))):
            fallback = self.reward_event(fix,now,loot,tier,done,rewards,effect)
        else:
            self.watch = None
            if under or self.lock or other:
                self.recent = None
        if loot!={} or tier is not None or any(QUANTITY.search(row) for row in rewards):
            self.last_loot = now
        self.tracking(tasks,now,done)
        # 奖励栏短暂漏字不会让原奖励重新变成新奖励。
        self.task_rewards = {k:t for k,t in self.task_rewards.items() if now-t<=1.2}
        matches = REWARD.findall(clean(''.join(rewards))) if loot is not None else ()
        seen = {k.replace('x','').replace('X','') for k in matches}
        fresh = seen-self.task_rewards.keys()
        self.task_rewards.update(dict.fromkeys(seen,now))
        had_chest = self.chest is not None
        opened = self.safe_event(fix,under,now,prompt,text,loot,rewards,done,tier)
        if not opened:
            opened = self.chest_event(fix,under,now,prompt,text,loot,done,tier)
        if had_chest and not self.chest:
            # 明确交互被反证取消时，同一帧的右侧奖励不能绕开这次拒绝。
            fallback = None
        opened = opened or fallback or street or wall or scene or festival
        if opened:
            self.scene = None
            self.festival_watch = None
            self.prompts.pop(opened[0],None)
            self.recent = None
            self.watch = None
            self.parts.clear()
            self.last_event = self.chest = self.first_part = None
            return opened
        return self.completion_event(banner,fix,under,now,done,prompt,fresh)

    def completion_event(self,banner: list[str],fix: Fix | None,under: bool,now: float,
                         done: set[int],prompt: str,fresh: set[str]) -> tuple[int,str] | None:
        n = self.identify(banner,fix,under)
        last = self.last_event
        if last and now-last[1]>.95:
            self.report('未记：完成提示未能复核',last[0])
            last = self.last_event = None
        if n is None:
            if any(banner) or prompt or self.chest or self.lock:
                self.last_event = None
            elif last and last[0] not in done and last[0] not in self.suppressed and QUESTS.get(last[0],{}).get('role'):
                # 只接续带任务名的完成横幅。单独晶体奖励也可能来自开箱。
                if any(v.startswith(('声望','盎司')) for v in fresh):
                    self.last_event = None
                    return last[0],'完成提示和延迟奖励'
            return None
        if n in done or n in self.suppressed:
            self.report('未记：已完成或刚撤销',n)
            self.last_event = None
            return None
        paid = QUESTS.get(n,{}).get('role') and fresh
        if paid or (last and last[0]==n and now>last[1]):
            self.last_event = None
            return n, '完成提示和奖励' if paid else '完成提示两帧'
        self.last_event = (n,now)
        self.report('等待：已读到完成提示，待复核',n)
        return None
