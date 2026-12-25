"""只匹配提示区中的明确结果。任务栏的目标单独处理，不作为完成证据。"""
import json
import math
import re
import unicodedata
from collections import deque
from zlib import crc32
from dataclasses import dataclass, field
from functools import lru_cache
from locator import BASE, LIBRARY, Fix
from quests import QUESTS, QIDS, close_enough
from atlas_data import BY_ID, INFO
from explore import CHESTS

LOCAL = ('解谜','密码箱','强敌','清剿','委托','危机','噩梦')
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
CODE_ACTION = re.compile(r'输入密码|密码箱|觅闻锁箱|开启锁箱|打开锁箱')
CODE_RESULT = re.compile(r'密码(?:输入)?正确|密码验证成功|解锁成功')
CODE_FAIL = re.compile(r'错误|不正确|不匹配|失败|取消|未成功|未开启|已中断')
# Windows 中文识别在交互栏把“撬锁”读成过“橇锁”。
LOCK_ACTION = re.compile('[撬橇]锁|开锁|[撬橇]开|保险箱')
LOCK_RESULT = re.compile('[撬橇]锁成功|开锁成功|成功[撬橇]开')
HIGH_SAFES = {BY_ID[k] for k in ('SF1001','SF0703','SF0503','SF0001') if k in BY_ID}


CHEST_ACTION = re.compile(r'(?:[开丌廾][启啓啟]|打开)[宝宔寶主][箱筘箝]')
LOOT = re.compile(r'(反应[釜斧莹]?晶体|[盎盍]司|(?:反应金晶体|[金盗]司)(?=\s?[xX]?\d)|声望)\s?[xX]?(\d*)')


BASIC = {'晶体':5,'盎司':1000,'声望':10}
STANDARD = {'晶体':10,'盎司':2000,'声望':20}
PRECIOUS = {'晶体':20,'盎司':4000,'声望':40}
CHEST_LOOT = {'基础':BASIC,'精工':STANDARD,'珍藏':PRECIOUS}
RUN_WAIT = 3.2
RUN_RADIUS = 48  # 地图像素，约 36 米
HIGH = {'晶体':50,'盎司':1500,'声望':30}


def chest_loot(lines: list[str]) -> dict[str,int | None] | None:
    items = {}
    # LC1101 实测错字。仅校正名称，不补缺失的数字。
    text = ' '.join(clean(line).replace('反应金品体','反应釜晶体') for line in lines)
    for label,digits in LOOT.findall(text):
        name = '晶体' if label.endswith('晶体') else '盎司' if label.endswith('司') else '声望'
        amount = int(digits) if digits and digits.isdecimal() and len(digits)<=6 else None
        if name in items and items[name]!=amount:
            return None
        items[name] = amount
    return items


@lru_cache(maxsize=512)
def fuzzy_name(name: str) -> re.Pattern:
    # 每个位置只容许一次替换、漏字或多字。名称已由 clean 限定成字母和数字。
    variants = [name[:i]+'.?'+name[i+1:] for i in range(len(name))]
    variants += [name[:i]+'.'+name[i:] for i in range(1,len(name))]
    return re.compile('|'.join(variants))


def safe_reward(lines:list[str],num:int) -> bool:
    # 保险箱常见两组奖励，逐行核对，避免把任务奖励的 15000 读成 1500。
    amounts = set()
    for line in lines:
        row = clean(line)
        match = re.search(r'(?:反应釜晶体|盎司|声望|[xX])(\d+)$',row)
        if match:
            amounts.add(match[1])
        elif re.fullmatch(r'\s*[×✕]\s*\d+\s*',line):
            amounts.add(row)
    expected = HIGH if num in HIGH_SAFES else STANDARD
    return amounts=={str(value) for value in expected.values()}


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
class StreetWatch:
    num: int
    last: float
    clean: int = 0
    paid: float | None = None
    parts: dict[str,int | None] = field(default_factory=dict)
    reads: int = 0
    extra: bool = False


STREET_WINDOW = 2.5


def conflicting_loot(loot,category: str) -> bool:
    expected = CHEST_LOOT[category]
    return any(v is not None and v!=expected[k] for k,v in loot.items())


def merge_loot(parts: dict[str,int | None],loot: dict[str,int | None]) -> bool:
    for kind,value in loot.items():
        old = parts.get(kind)
        if old is not None and value is not None and old!=value:
            return False
        if old is None:
            parts[kind] = value
    return True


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
        self.street_watch: StreetWatch | None = None
        self.last_package = -10.
        self.wall: tuple[int,float,int] | None = None
        self.chests = {n:s for n,s in spots.items() if s.category in CHESTS and not s.underground}
        self.chest: tuple[tuple[int,...],float] | None = None
        self.lock = None
        self.parts: dict[str,int | None] = {}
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
        while self.positions and now-self.positions[0].at>6:
            self.positions.popleft()
        self.prompts = {n:t for n,t in self.prompts.items() if now-t<=6}
        locks = tuple(n for group in (self.safes,self.codes) for n,s in group.items()
                      if not s.underground and math.hypot(s.x-fix.x,s.y-fix.y)<=6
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
            if origin and start-origin.at<=.45 and origin.ids==ids and len(origin.locks)==1:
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
        return tuple(n for n,s in self.chests.items() if math.hypot(s.x-fix.x,s.y-fix.y)<=6)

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
            if previous and previous.paid and previous.num==n and 0<=now-previous.at<=1.25:
                self.recent = previous
            else:
                self.recent = Recall(n,now,tier is not None or numbers>0)

    def same_reward(self,ids,now: float,loot,tier) -> bool:
        # 自动核对超时后，连续显示的同一笔奖励只保留补记机会，不续期。
        item = self.recent
        return bool(item and item.paid and item.num in ids and loot is not None
                    and (not loot and tier is None or now-self.last_loot<=.95)
                    and self.matching_chests((item.num,),tier,loot))

    def reset(self):
        self.street_watch = None
        self.last_package = -10.
        self.wall = None
        self.positions.clear()
        self.prompts.clear()
        self.recent = None
        self.last_goal = self.last_event = None
        self.watch = None
        self.lock = self.chest = None
        self.parts.clear()
        self.last_loot = -10.
        self.task_rewards.clear()

    def collect(self, loot: dict[str,int | None], now: float) -> bool:
        """只合并本次交互第一条奖励之后的短窗口，不用重复行续期。"""
        if not self.parts:
            self.first_part = now
        if not 0 <= now-self.first_part <= 1.2:
            return False
        return merge_loot(self.parts,loot)

    def cancel_chest(self, reason: str, keep_recent: bool = False):
        if not keep_recent:
            self.recent = None
        if self.chest:
            self.report(reason,*self.chest[0])
            self.chest = None
            self.parts.clear()

    def chest_event(self,fix,under,now,prompt,text,loot,done,tier=None) -> tuple[int,str] | None:
        # 低档保险箱与精工箱奖励相同。必须由普通箱交互开始，禁止串用开锁结果。
        if (under or self.lock or CODE_FAIL.search(text+prompt) or LOCK_ACTION.search(prompt+text)
                or CODE_ACTION.search(prompt+text) or CODE_RESULT.search(text)
                or POSITIVE.search(text.replace('宝箱已开启','')) or NEGATIVE.search(text+prompt)):
            self.cancel_chest('未记：其他交互、任务结果或取消')
            return None
        button = CHEST_ACTION.search(prompt)
        # 奖励第一行和按键提示可能同时出现。仅接续此前确认的交互，提示消失后再落账。
        overlap = button and self.chest and (loot or tier is not None)
        if button and not overlap:
            ids = self.near_chests(fix,under)
            if loot is None or loot or tier is not None or now-self.last_loot<.75 or POSITIVE.search(prompt):
                self.report('未记：交互提示与已有奖励重叠',*ids)
                self.cancel_chest('未记：交互提示与已有奖励重叠')
                return None
            if not ids:
                nearby = self.reward_ids(fix)
                if self.recent and nearby and self.recent.num not in nearby:
                    self.cancel_chest('未记：交互期间出现新邻箱')
                self.report('未记：开箱位置不可靠或超出范围')
                return None
            if self.chest and now-self.chest[1]<=6:
                # 定位抖动不能让邻箱或已收点从本次候选里消失。
                ids = tuple(sorted(set(ids).union(self.chest[0])))
            if all(n in done or n in self.suppressed for n in ids):
                self.cancel_chest('未记：点位已收或刚撤销')
                return None
            self.parts.clear()
            self.chest = ids,now
            self.note_candidates(ids,now)
            self.remember(ids,now,done,prompt=True)
            self.chest_tier = None
            self.report('交互：开启宝箱，等待新奖励',*ids)
            return None
        if not self.chest:
            return None
        ids,start = self.chest
        distance = min(math.hypot(self.chests[n].x-fix.x,self.chests[n].y-fix.y) for n in ids) if fix else 0
        extended = distance>36 or (distance>24 and now-start>2.4)
        if (now-start>6 or distance>RUN_RADIUS or (distance>24 and not self.running(start,now))
                or (extended and (now-start>RUN_WAIT or len(ids)!=1 or self.neighbors(ids[0])))):
            self.cancel_chest('未记：开箱超时或已远离',keep_recent=True)
            return None
        if loot is None or not self.collect(loot,now):
            expired = now-self.first_part>1.2 if self.parts else False
            self.cancel_chest('未记：奖励数值冲突或间隔过长',
                              keep_recent=expired and self.same_reward(ids,now,loot,tier))
            return None
        if self.chest_tier is None:
            self.chest_tier = tier
        hits = self.matching_chests(ids,self.chest_tier,self.parts)
        if not hits or tier not in (None,self.chest_tier):
            self.cancel_chest('未记：开箱奖励与候选档位冲突')
            self.watch = None
            return None
        if loot or tier is not None:
            self.remember(ids,now,done,self.chest_tier,self.parts,prompt=True)
        if loot and not button:
            return self.match_chest(ids,hits,done,now,distance>24)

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
        if not fix or under or fix.score<.60:
            return None
        nearby = sorted((math.hypot(s.x-fix.x,s.y-fix.y),n)
                        for group in (self.safes,self.codes) for n,s in group.items() if not s.underground)
        if not nearby or nearby[0][0]>6:
            return None
        # 已收的同坐标保险箱也参与排除，以免把同一条提示分给另一只。
        if len(nearby)>1 and nearby[1][0]-nearby[0][0]<4:
            return None
        # 本地合并后重叠点只显示一次，仍不能把提示归给某一只。
        num = nearby[0][1]
        return None if INFO.get(num,{}).get('ambiguous') else num

    def cancel_lock(self,reason:str):
        if self.lock:
            self.report(reason,self.lock[0])
            self.lock = None
            self.parts.clear()

    def safe_event(self,fix,under,now,prompt,text,loot,rewards,done) -> tuple[int,str] | None:
        result = text+' '+prompt
        if under or CODE_FAIL.search(result) or NEGATIVE.search(result) or CHEST_ACTION.search(prompt):
            self.cancel_lock('未记：开锁取消、失败或切换交互')
            return None
        n = self.near_lock(fix,under)
        if self.lock:
            key,start = self.lock
            s = self.spots[key]
            moved = fix and fix.score>=.6 and math.hypot(s.x-fix.x,s.y-fix.y)>12
            if now-start>90 or (moved and now-start>5) or (n and n!=key) or key in done or key in self.suppressed:
                self.cancel_lock('未记：开锁超时、离开或点位变化')
                return None
            if key in self.codes:
                if '保险箱' not in result and (CODE_OPEN.search(result) or CODE_RESULT.search(result)):
                    self.lock = None
                    return key,'密码箱解锁成功'
            elif LOCK_RESULT.search(result) or SAFE_OPEN.search(result):
                self.lock = None
                return key,'保险箱开锁成功'
        code = CODE_ACTION.search(prompt) and not (CODE_OPEN.search(result) or CODE_RESULT.search(result))
        safe = LOCK_ACTION.search(prompt) and not (SAFE_OPEN.search(result) or LOCK_RESULT.search(result))
        if code or safe:
            if n is None:
                self.report('未记：开锁位置不可靠或相邻点难以区分')
            elif n not in done and n not in self.suppressed and ((code and n in self.codes) or (safe and n in self.safes)):
                if safe and (loot or loot is None or now-self.last_loot<.75 or safe_reward(rewards,n)):
                    self.report('未记：撬锁提示与已有奖励重叠',n)
                    self.cancel_lock('未记：撬锁提示与已有奖励重叠')
                    return None
                self.chest = None
                self.parts.clear()
                self.lock = n,now
                self.report('交互：等待密码结果' if code else '交互：等待撬锁结果',n)
            return None
        if self.lock and self.lock[0] in self.safes:
            return self.match_safe(self.lock[0],now,loot,rewards)
        return None

    def match_safe(self,key,now,loot,rewards) -> tuple[int,str] | None:
        expected = HIGH if key in HIGH_SAFES else STANDARD
        if loot is None or any(v is not None and v!=expected[k] for k,v in loot.items()):
            self.cancel_lock('未记：保险箱奖励数值不符')
            return None
        if not self.collect(loot,now):
            self.cancel_lock('未记：保险箱奖励间隔过长')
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
        if NEGATIVE.search(text) or re.search(r'\d+\s*[/／]\s*\d+', ''.join(lines)):
            return None
        if SAFE_OPEN.search(text):
            return self.near_safe(fix,under)
        if CODE_OPEN.search(text) and not CODE_FAIL.search(text):
            n = self.near_lock(fix,under)
            return n if n in self.codes else None
        if not POSITIVE.search(text):
            return None
        names = self.titles(text,self.names)
        if len(names)!=1:
            return None
        ids = self.names[names[0]]
        s = self.spots[ids[0]]
        if s.category in ('差事','轶闻'):
            if not re.search(r'(任务|轶闻|差事|委托)已?完成|已完成',text) or '挑战' in text:
                return None
            return ids[0] if len(ids)==1 else None
        if not fix or fix.score<.55:
            return None
        if s.category=='流言':
            if '流言' not in text:
                return None
            hits = [n for n in ids if not under and close_enough(n,fix,0)]
            return hits[0] if len(hits)==1 else None
        if s.category=='密码箱':
            return None
        if not re.search('挑战成功|挑战完成|解谜完成|已完成|委托完成|清剿完成|修复成功',text):
            verbs = {'关闭故障电网':'已关闭','重启极锥':'已重启','古迹修复':'已修复',
                     '校准故障灯具':'已校准','重现街景':'已复原'}
            if verbs.get(s.name,'#') not in text:
                return None
        # 同名点都参与比较，已记过的邻点也不能排除。
        ranking = sorted((math.hypot(p.x-fix.x,p.y-fix.y),n) for n in ids
                         if (p:=self.spots[n]).underground==under)
        if not ranking or ranking[0][0]>15 or (len(ranking)>1 and ranking[1][0]-ranking[0][0]<7):
            return None
        return ranking[0][1]

    def reward_ids(self,fix) -> tuple[int,...]:
        # 只扩大观察范围。位置偏弱时需要两次近距离定位以及匹配档位的五行奖励。
        if not fix or fix.score<.45:
            return ()
        return tuple(n for n,s in self.chests.items() if math.hypot(s.x-fix.x,s.y-fix.y)<=6)

    def neighbors(self,n: int) -> set[str]:
        # 两个半径为 6 的交互范围可能重叠，已收点也参与排歧，但不能作为新目标。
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
        recent = {k for k,t in self.prompts.items() if 0<=now-t<=6}
        return category not in self.neighbors(n) and not any(
            k!=n and self.chests[k].category==category for k in recent.union(ids))

    def reward_watch(self,fix: Fix | None,now: float) -> ChestWatch | None:
        ids = self.reward_ids(fix)
        w = self.watch
        if any(self.neighbors(n) & {'保险箱','密码箱'} for n in ids):
            return None
        if w and (w.distant or now-w.last>.95 or not ids) and self.follow_reward(w,fix,now):
            w.distant = True
            return w
        if w and (w.distant or not 0 < now-w.last <= .95):
            w = None
        if (w and ids!=w.ids and w.clean>=2 and now-w.near<=RUN_WAIT
                and not set(ids).difference(w.ids)):
            if not fix:
                return w
            distance = max(math.hypot(fix.x-self.chests[n].x,fix.y-self.chests[n].y) for n in w.ids)
            moving = (not ids and w.started is not None and now-w.started<=1.25
                      and w.previous and math.hypot(fix.x-w.previous.x,fix.y-w.previous.y)<=12)
            if distance<=(24 if moving else 16):
                return w
        if not ids:
            return None
        if not w or ids!=w.ids:
            w = ChestWatch(ids,now,now)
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
        if distance>RUN_RADIUS or first-w.strong_at>RUN_WAIT or now-first>1.25:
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
        if w.verified and w.started is not None and at-w.started<=1.25:
            return n
        if tier is not None or (self.chest and self.chest[0]==w.ids and 0<at-self.chest[1]<=RUN_WAIT):
            return n
        return None

    def reward_event(self,fix,now,loot,tier,done,rewards,effect) -> tuple[int,str] | None:
        blank = loot=={} and tier is None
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
        expired = w.clean<2 or now-w.started>1.25
        if (expired or loot is None or (tier is not None and w.tier not in (None,tier))
                or not merge_loot(w.parts,loot)):
            if not expired or not self.same_reward(ids,now,loot,tier):
                self.recent = None
            self.report('未记：奖励已存在、超时或数值冲突',*ids)
            return None
        if tier is not None:
            w.tier = tier
            w.images += 1
        hits = self.matching_chests(ids,w.tier,w.parts)
        self.remember(ids,w.started,done,w.tier,w.parts)
        if not hits:
            self.report('未记：奖励与候选档位冲突',*ids)
            return None
        if len(hits)==1:
            n = hits[0]
            if n in done or n in self.suppressed or not self.unique_chest(n,ids,now):
                self.report('未记：同档邻箱、已收或刚撤销',*ids)
                return None
            if self.reward_verified(w,n,loot,rewards,effect):
                return n,'开箱动画和新奖励' if effect else '右侧新奖励复核'
        self.report('等待：新奖励需复核档位和数字',*ids)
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
            if w.verified and (loot==PRECIOUS if category=='珍藏' else any(v is not None for v in loot.values())):
                return True
            w.verified = True
        return False

    def near_street(self,fix: Fix | None,under: bool) -> int | None:
        if not fix or fix.score<.45:
            return None
        # 已记过的邻点也参与排歧，不能把旧奖励分给旁边的未收点。
        near = [(n,d) for n,s in self.street.items()
                if s.underground==under and (d:=math.hypot(s.x-fix.x,s.y-fix.y))<=10]
        if len(near)!=1:
            return None
        n,d = near[0]
        if d>6 or INFO.get(n,{}).get('ambiguous'):
            return None
        if self.street[n].category=='包裹':
            return n if fix.score>=.60 else None
        # 邮筒与基础箱的奖励相同。交互范围重叠时不按距离猜。
        p = self.street[n]
        if any(s.underground==under and s.category in (*CHESTS,'节庆箱','保险箱','密码箱','解谜')
               and math.hypot(s.x-p.x,s.y-p.y)<=12 for s in self.spots.values()):
            return None
        return n

    def package_path(self,w: StreetWatch,fix: Fix | None,now: float) -> bool:
        # 只在明确读到包裹奖励后查轨迹。途中经过第二个街头收集点时放弃归属。
        p = self.street[w.num]
        if (p.category!='包裹' or p.underground or not fix or fix.score<.60
                or math.hypot(fix.x-p.x,fix.y-p.y)>32 or not self.running(w.last,now)):
            return False
        path = [pos.fix for pos in self.positions if w.last<pos.at<=now]
        path.append(fix)
        if any(not point or math.hypot(point.x-p.x,point.y-p.y)>32 for point in path):
            return False
        return not any(n!=w.num and not s.underground and math.hypot(s.x-p.x,s.y-p.y)<=42
                       and any(math.hypot(point.x-s.x,point.y-s.y)<=10 for point in path)
                       for n,s in self.street.items())

    def street_event(self,fix,under,now,done,rewards,loot,other,tier) -> tuple[int,str] | None:
        w,self.street_watch = self.street_watch,None
        # Windows 识别会在汉字之间插入空格。保留乘号，避免把任务计数当作奖励。
        package = any(re.fullmatch(r'迷失包裹[×✕xX]1',''.join(unicodedata.normalize('NFKC',line).split()))
                      for line in rewards)
        fresh = now-self.last_package>4
        if package:
            self.last_package = now
        n = self.near_street(fix,under)
        if (package and fresh and not under and w and w.clean and n is None
                and 0<now-w.last<=STREET_WINDOW and self.package_path(w,fix,now)):
            n = w.num
        if w and w.num!=n and self.street[w.num].category=='邮筒' and (loot or w.paid is not None):
            self.report('未记：邮筒奖励期间位置丢失或目标变化',w.num)
        if (n is None or n in done or n in self.suppressed or self.chest or self.lock or self.last_event
                or tier is not None or loot is None or POSITIVE.search(other) or NEGATIVE.search(other)
                or CHEST_ACTION.search(other) or LOCK_ACTION.search(other) or CODE_ACTION.search(other)):
            return None
        mailbox = self.street[n].category=='邮筒'
        if mailbox and rewards:
            # MB0106 的奖励名有实测错字，数值仍须由原行读出。
            loot = chest_loot([row.replace('反应釜品体','反应釜晶体').replace('反应签品体','反应釜晶体')
                               .replace('盗益司','盎司') for row in rewards])
            if loot is None:
                self.report('未记：邮筒同项奖励数值冲突',n)
                return None
        if not w or w.num!=n or not 0<now-w.last<=STREET_WINDOW:
            w = StreetWatch(n,now)
            self.report('扫描：附近有邮筒' if mailbox else '扫描：附近有迷失包裹',n)
        w.last = now
        if not loot and not package and w.paid is None:
            if now-self.last_loot>1.5 and fresh:
                w.clean += 1
                self.street_watch = w
            return None
        if not mailbox:
            if package and fresh and not loot and w.clean:
                return n,'迷失包裹拾取奖励'
            if package:
                self.report('未记：包裹奖励已存在或缺少拾取前定位',n)
            return None
        if package or w.clean<2 or not loot or conflicting_loot(loot,'基础'):
            self.report('未记：邮筒缺少连续空奖励栏或奖励不符',n)
            return None
        # 奖励逐行出现。只合并第一行起的短窗口，重复出现的行不续期。
        if w.paid is None:
            w.paid = now
        if now-w.paid>STREET_WINDOW or not merge_loot(w.parts,loot):
            self.report('未记：邮筒奖励超时或数值冲突',n)
            return None
        if sum(v is not None for v in loot.values())>=2:
            w.reads += 1
            w.extra |= any(re.search(r'[×✕xX]\s*2\s*$',line) for line in rewards)
        if w.reads>=2 and w.parts==BASIC and w.extra:
            return n,'邮筒附近两帧新奖励'
        self.report('等待：邮筒新奖励待复核' if w.reads<2 else '等待：邮筒缺少完整数值或额外物品',n)
        self.street_watch = w
        return None

    def late_street(self,regions,fix: Fix,current: Fix | None,at: float,now: float,done) -> tuple[int,str] | None:
        # 慢帧只续接原来的街头收集点，不能启动新识别或确认任务。
        w = self.street_watch
        if not w or not w.clean:
            return None
        if (now-at>STREET_WINDOW or not 0<at-w.last<=STREET_WINDOW
                or (self.near_street(current,False)!=w.num and not self.package_path(w,current,now))
                or (self.near_street(fix,False)!=w.num and not self.package_path(w,fix,at))):
            self.report('未记：街头收集识别超时或位置变化',w.num)
            self.street_watch = None
            return None
        rewards = regions[2]
        other = clean(''.join(regions[1]))
        if len(regions)>3:
            other += clean(''.join(regions[3]))
        loot = chest_loot(rewards)
        event = self.street_event(fix,False,at,done,rewards,loot,other,None)
        if loot or loot is None:
            self.last_loot = at
        return event

    def wall_event(self,tasks,rewards,fix,under,now,done,other,tier) -> tuple[int,str] | None:
        # WG1102 通关没有完成横幅。只在连续看清小游戏目标后核对新奖励。
        prior,self.wall = self.wall,None
        task = clean(''.join(tasks))
        active = '墙壁上的游戏' in task and '移动小球到指定位置' in task
        if (not (active or prior) or not fix or fix.score<.60 or self.chest or self.lock
                or self.last_event or tier not in (None,1) or CODE_FAIL.search(task+other)
                or NEGATIVE.search(other) or POSITIVE.search(other) or CHEST_ACTION.search(other)):
            return None
        ids = [n for n in self.names.get('墙壁上的游戏',()) if (s:=self.spots[n]).underground==under
               and math.hypot(s.x-fix.x,s.y-fix.y)<=12]
        if len(ids)!=1 or ids[0] in done or ids[0] in self.suppressed:
            return None
        n = ids[0]
        count = prior[2] if prior and prior[0]==n and 0<now-prior[1]<=1.6 else 0
        if active:
            if chest_loot(rewards)=={} and tier is None and now-self.last_loot>1.2:
                self.wall = n,now,count+1
            return None
        if not prior or prior[0]!=n or prior[2]<2 or not 0<now-prior[1]<=4:
            return None
        if not rewards:
            self.wall = prior
            return None
        # 和精工箱同档。附近有宝箱、锁箱或邮筒时不靠奖励猜来源。
        s = self.spots[n]
        if any(p.underground==under and p.category in (*CHESTS,'节庆箱','保险箱','密码箱','邮筒')
               and math.hypot(p.x-s.x,p.y-s.y)<=18 for p in self.spots.values()):
            return None
        rows = [clean(row).replace('反应签品体','反应釜晶体').replace('益司','盎司')
                .replace('产望','声望') for row in rewards]
        if chest_loot(rows)==STANDARD and any(re.search(r'[×✕xX]\s*2\s*$',row) for row in rewards):
            return n,'墙壁游戏目标消失和新奖励'
        return None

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
        fallback = None
        other = text+prompt
        street = self.street_event(fix,under,now,done,rewards,loot,other,tier)
        wall = self.wall_event(tasks,rewards,fix,under,now,done,other,tier)
        if (len(regions)>3 and not under and not self.lock and not self.last_event
                and not (CODE_ACTION.search(other) or LOCK_ACTION.search(other) or CODE_FAIL.search(other)
                         or CODE_RESULT.search(other) or NEGATIVE.search(other) or POSITIVE.search(other))):
            fallback = self.reward_event(fix,now,loot,tier,done,rewards,effect)
        else:
            self.watch = None
            if under or self.lock or other:
                self.recent = None
        if loot or loot is None or tier is not None:
            self.last_loot = now
        self.tracking(tasks,now,done)
        # 奖励栏短暂漏字不会让原奖励重新变成新奖励。
        self.task_rewards = {k:t for k,t in self.task_rewards.items() if now-t<=1.2}
        seen = {k.replace('x','').replace('X','') for k in REWARD.findall(clean(''.join(rewards)))}
        fresh = seen-self.task_rewards.keys()
        self.task_rewards.update(dict.fromkeys(seen,now))
        opened = self.safe_event(fix,under,now,prompt,text,loot,rewards,done)
        if not opened:
            opened = self.chest_event(fix,under,now,prompt,text,loot,done,tier)
        opened = opened or fallback or street or wall
        if opened:
            self.prompts.pop(opened[0],None)
            self.recent = None
            self.watch = None
            self.parts.clear()
            self.last_event = self.chest = None
            return opened
        n = self.identify(banner,fix,under)
        last = self.last_event
        if not text and not prompt:
            self.suppressed.clear()
        if last and now-last[1]>.95:
            self.report('未记：完成提示未能复核',last[0])
            last = self.last_event = None
        if n is None:
            if text or prompt or self.chest or self.lock:
                if POSITIVE.search(text):
                    self.report('未记：完成提示不明确或位置有歧义')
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
