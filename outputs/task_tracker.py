"""只匹配提示区中的明确结果。任务栏的目标单独处理，不作为完成证据。"""
import json
import math
import re
import unicodedata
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
HIGH = {'晶体':50,'盎司':1500,'声望':30}


def chest_loot(lines: list[str]) -> dict[str,int | None] | None:
    items = {}
    for label,digits in LOOT.findall(' '.join(clean(line) for line in lines)):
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


@dataclass
class Recall:
    num: int
    at: float
    paid: bool
    reminded: bool = False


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
        if n in done or n in self.suppressed or not self.unique_chest(n,ids):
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
        if overlap and set(self.near_chests(fix,under)).difference(self.chest[0]):
            self.cancel_chest('未记：交互期间出现新邻箱')
            return None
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
            self.remember(ids,now,done,prompt=True)
            self.chest_tier = None
            self.report('交互：开启宝箱，等待新奖励',*ids)
            return None
        if not self.chest:
            return None
        ids,start = self.chest
        if now-start>6 or (fix and fix.score>=.60 and all(
                math.hypot(self.chests[n].x-fix.x,self.chests[n].y-fix.y)>24 for n in ids)):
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
            return self.match_chest(ids,hits,done)

    def match_chest(self,ids,hits,done) -> tuple[int,str] | None:
        loot = self.parts
        if len(loot)<2:
            self.report('等待：只识别到一项奖励',*ids)
            return None
        adjacent = len(ids)>1 or self.neighbors(ids[0]) & set(CHESTS)
        if adjacent or self.chests[ids[0]].category=='珍藏':
            if len(loot)<3 or None in loot.values():
                self.report('等待：相邻宝箱缺少完整数值' if adjacent else '等待：珍藏箱缺少完整数值',*ids)
                return None
            if len(hits)!=1 or not self.unique_chest(hits[0],ids):
                self.cancel_chest('未记：无法区分相邻宝箱')
                return None
            ids = hits
        if ids[0] in done or ids[0] in self.suppressed:
            self.cancel_chest('未记：点位已收或刚撤销')
            return None
        self.chest = None
        self.parts.clear()
        return ids[0],'开箱文字奖励'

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

    def unique_chest(self,n: int,ids: tuple[int,...]) -> bool:
        category = self.chests[n].category
        return category not in self.neighbors(n) and not any(
            k!=n and self.chests[k].category==category for k in ids)

    def reward_watch(self,fix: Fix | None,now: float) -> ChestWatch | None:
        ids = self.reward_ids(fix)
        w = self.watch
        if w and not 0 < now-w.last <= .95:
            w = None
        if any(self.neighbors(n) & {'保险箱','密码箱'} for n in ids):
            return None
        if w and ids!=w.ids and w.clean>=2 and now-w.near<=3.2:
            # 进入新箱范围要重新看两次空白栏。走开或奖励已出现时只复核原来的箱子。
            entering = set(ids).difference(w.ids)
            if not entering and (not ids or set(ids).intersection(w.ids)):
                # 已有新奖励，且上一帧仍在附近，才允许继续核对跑开后的尾行。
                moving = (not ids and w.started is not None and now-w.started<=1.25
                          and fix and w.previous and not self.near_lock(fix,False)
                          and math.hypot(fix.x-w.previous.x,fix.y-w.previous.y)<=12)
                limit = 24 if moving else 16
                if not fix or all(math.hypot(fix.x-self.chests[n].x,fix.y-self.chests[n].y)<=limit for n in w.ids):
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
            if n in done or n in self.suppressed or not self.unique_chest(n,ids):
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
        # 珍藏箱与部分任务都给 20 晶体。文字参与判断时必须凑齐三项，不推断总行数。
        if category=='珍藏' and w.parts and w.parts!=PRECIOUS:
            return False
        if len(w.ids)>1 or self.neighbors(n) & set(CHESTS):
            # 邻箱必须图文相符，单靠动画、连续图像或不完整文字不猜。
            return w.tier is not None and numbers>=1 and (numbers>=2 or w.images>=2)
        if w.images:
            return w.images>=2 or numbers>0 or effect
        if w.strong_at is None or w.started-w.strong_at>1.2:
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
        fallback = None
        other = text+prompt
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
        opened = opened or fallback
        if opened:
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
