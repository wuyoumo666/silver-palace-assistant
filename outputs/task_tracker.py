"""只匹配提示区中的明确结果。任务栏的目标单独处理，不作为完成证据。"""
import json
import math
import re
import unicodedata
from zlib import crc32
from functools import lru_cache
from locator import BASE, Fix
from quests import QUESTS, QIDS, close_enough
from atlas_data import BY_ID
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
LOOT = re.compile(r'(反应[釜斧莹]?晶体|[盎盍]司|声望)[xX]?(\d*)')


def chest_loot(lines: list[str]) -> dict[str,int | None]:
    items = {}
    for label,digits in LOOT.findall(clean(' '.join(lines))):
        name = '晶体' if label.endswith('晶体') else '盎司' if label.endswith('司') else '声望'
        amount = int(digits) if digits and digits.isdecimal() and len(digits)<=6 else None
        if name in items and items[name]!=amount:
            return {}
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
    expected = {'50','1500','30'} if num in HIGH_SAFES else {'10','2000','20'}
    return expected<=amounts


def clean(s:str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKC',s) if c.isalnum())


def signature(s:str) -> str:
    return f'{len(s)}-{crc32(s.encode())}'


@lru_cache(maxsize=1)
def objectives():
    path = BASE/'objectives.json'
    return json.loads(path.read_text('utf8')) if path.is_file() else {}


def objective(text:str, title:int|None) -> tuple[int,int]|None:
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


class Tracker:
    def __init__(self,spots):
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
        self.lock_reward = self.chest_reward = False

    def near_chests(self,fix: Fix | None,under: bool) -> tuple[int,...]:
        if under or not fix or fix.score<.60:
            return ()
        return tuple(n for n,s in self.chests.items() if math.hypot(s.x-fix.x,s.y-fix.y)<=6)

    def chest_event(self,fix,under,now,buttons,banner,rewards,done) -> tuple[int,str] | None:
        prompt = clean(''.join(buttons))
        text = clean(''.join(banner))
        loot = chest_loot(rewards)
        fresh = len(loot)>=2 and not self.chest_reward
        self.chest_reward = len(loot)>=2
        # 低档保险箱与精工箱奖励相同。必须由普通箱交互开始，禁止串用开锁结果。
        if (under or self.lock or CODE_FAIL.search(text+prompt) or LOCK_ACTION.search(prompt+text)
                or CODE_ACTION.search(prompt+text) or CODE_RESULT.search(text)
                or POSITIVE.search(text.replace('宝箱已开启','')) or NEGATIVE.search(text)):
            self.chest = None
            return None
        if CHEST_ACTION.search(prompt):
            if POSITIVE.search(prompt):
                self.chest = None
                return None
            ids = self.near_chests(fix,under)
            if ids and not loot and not NEGATIVE.search(prompt) and not all(n in done for n in ids):
                self.chest = ids,now
            elif loot or NEGATIVE.search(prompt):
                self.chest = None
            return None
        if not self.chest:
            return None
        ids,start = self.chest
        if now-start>6 or (fix and fix.score>=.60 and all(
                math.hypot(self.chests[n].x-fix.x,self.chests[n].y-fix.y)>24 for n in ids)):
            self.chest = None
            return None
        if (loot.get('盎司')==1500 or loot.get('声望')==30 or
                any((loot.get(k) or 0)>limit for k,limit in [('晶体',20),('盎司',4000),('声望',40)])):
            self.chest = None
            return None
        if len(ids)>1 and len(loot)<3:
            self.chest_reward = False
            return None
        if not fresh:
            return None
        self.chest = None
        if len(ids)>1:
            # 仅精工有开箱实录。保留同范围内的已收点，避免旧奖励被分给邻箱。
            if loot!={'晶体':10,'盎司':2000,'声望':20}:
                return None
            ids = tuple(n for n in ids if self.chests[n].category=='精工')
        if len(ids)==1 and ids[0] not in done and ids[0] not in self.suppressed:
            return ids[0],'开箱文字奖励'
        return None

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
        return nearby[0][1]

    def safe_event(self,fix,under,now,buttons,banner,rewards,done) -> tuple[int,str]|None:
        n = self.near_lock(fix,under)
        prompt = clean(''.join(buttons))
        text = clean(''.join(banner))
        key = self.lock[0] if self.lock else n
        paid = key in self.safes and safe_reward(rewards,key)
        fresh = paid and not self.lock_reward
        self.lock_reward = paid
        if under or CODE_FAIL.search(text+prompt) or CHEST_ACTION.search(prompt):
            self.lock = None
            return None
        if n and n not in done and n not in self.suppressed:
            if n in self.codes and CODE_ACTION.search(prompt):
                if not (CODE_OPEN.search(text+prompt) or CODE_RESULT.search(text+prompt)):
                    if not NEGATIVE.search(prompt):
                        self.lock = (n,now)
                    return None
            elif n in self.safes and LOCK_ACTION.search(prompt):
                if not NEGATIVE.search(prompt) and not SAFE_OPEN.search(prompt) and not paid:
                    self.lock = (n,now)
                return None
        if self.lock is None:
            return None
        key,start = self.lock
        s = self.spots[key]
        moved = fix and fix.score>=.6 and math.hypot(s.x-fix.x,s.y-fix.y)>12
        if (now-start>90 or (moved and now-start>5) or (n and n!=key)
                or key in done or key in self.suppressed):
            self.lock = None
            return None
        if key in self.codes:
            # 密码输入界面会遮住小地图，沿用交互时锁定的唯一点位。普通奖励不算证据。
            result = text+' '+prompt
            if (not NEGATIVE.search(result) and '保险箱' not in result
                    and (CODE_OPEN.search(result) or CODE_RESULT.search(result))):
                self.lock = None
                return key,'密码箱解锁成功'
            return None
        success = LOCK_RESULT.search(text) or SAFE_OPEN.search(text)
        if not NEGATIVE.search(text) and (fresh or success):
            self.lock = None
            return key,'保险箱撬锁奖励' if fresh else '保险箱开锁成功'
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

    def feed(self,regions,fix,under,now,done) -> tuple[int,str]|None:
        tasks,banner,reward = regions[:3]
        buttons = regions[3] if len(regions)>3 else []
        if now-self.last_time>1.6:
            self.last_goal = self.last_event = None
        self.last_time = now
        self.tracking(tasks,now,done)
        opened = self.safe_event(fix,under,now,buttons,banner,reward,done)
        if opened:
            self.chest = self.last_event = None
            return opened
        chest = self.chest_event(fix,under,now,buttons,banner,reward,done)
        if chest:
            self.last_event = None
            return chest
        n = self.identify(banner,fix,under)
        repeat = n is not None and self.last_event==n
        self.last_event = n
        if not banner:
            self.suppressed.clear()
        if n is None or n in done or n in self.suppressed:
            return None
        paid = n in QUESTS and QUESTS[n].get('role') and REWARD.search(clean(''.join(reward)))
        if repeat or paid:
            return n, '完成提示和奖励' if paid else '完成提示两帧'
        return None
