import json
import math
from dataclasses import dataclass
from locator import BASE, ROOT, Fix
from atlas_data import INFO, SUPPLEMENT
from quests import QUESTS, position

CHESTS = ('基础', '精工', '珍藏')
GEMS = ('#f9e4b7', '#92ceff', '#ffb35e')
MATERIALS = ('槲寄生','液银','小罐螺','白砂','电激核心','花束')
PUZZLES = ('液银操控互动墙','把小球移到目标','搬运电激核心',
           '','', '照记录归位物品','按序投入电胞','校准故障灯具','收集古迹碎片')


@dataclass(frozen=True)
class Spot:
    x: float
    y: float
    category: str
    name: str
    area: int
    underground: bool
    color: str
    code: str = ''
    tip: str = ''


def catalog(chests: list[list[int]]) -> dict[int, Spot]:
    data = json.loads((BASE/'explore.json').read_text('utf8'))
    spots = {n: Spot(x/2,y/2,CHESTS[t],CHESTS[t]+'宝箱',d,bool(z),GEMS[t])
             for n,x,y,t,d,z in chests}
    # 保留原有宝箱编号。新增点位按类别分开，防止同号机关覆盖宝箱进度。
    for index,(key,layer) in enumerate(data['layers'].items(),1):
        for n,x,y,t,d,z in layer['points']:
            code = data['codes'].get(str(n),'') if key == 'enigma' else ''
            category = '密码箱' if code else layer['title']
            color = '#e4abff' if key=='enigma' else '#85e0be' if category in MATERIALS else '#a6c8fa'
            ident = -(index*10**10+n)
            tip = PUZZLES[t] if key=='enigma' else ''
            spots[ident] = Spot(x/2,y/2,category,layer['names'][t],d,bool(z),color,code,tip)
    if BASE==ROOT and SUPPLEMENT:
        for n in SUPPLEMENT['omit']:
            spots.pop(n,None)
        spots.update({int(n):Spot(**spot) for n,(_,spot) in SUPPLEMENT['add'].items()})
    for n,q in QUESTS.items():
        color = {'差事':'#75dece','轶闻':'#e4abff','流言':'#b1caff'}[q['kind']]
        spots[n] = Spot(*position(n,0),q['kind'],q['title'],q['area'],False,color)
    return spots


class Planner:
    def __init__(self, points: list[list[int]]):
        self.spots = catalog(points)
        self.categories = list(dict.fromkeys([*CHESTS,*(s.category for s in self.spots.values())]))
        self.chests = {n for n,s in self.spots.items() if s.category in (*CHESTS,'节庆箱','密码箱','保险箱')}
        self.locks = {n:s for n,s in self.spots.items() if s.code}
        self.grids = {n:s for n,s in self.spots.items() if s.name=='关闭故障电网'}
        self.grid_near = self.nearby_grids()
        self.rewards = self.puzzle_chests()
        self.mechanisms = {box:n for n,box in self.rewards.items()}
        self.selected = set(CHESTS)
        self.enabled = True
        self.prefer = False
        self.route: list[int] = []
        self.best = math.inf
        self.signature = None
        self.skipped: set[int] = set()
        self.deferred: set[int] = set()
        self.pinned: int | None = None

    def nearby_grids(self) -> dict[int,int]:
        # 只给同层且位置重合的精工箱显示电网按钮。
        pairs = {}
        for n,box in self.spots.items():
            if box.category!='精工' or 'z' not in INFO.get(n,{}):
                continue
            hits = [g for g,s in self.grids.items() if s.area==box.area and
                    s.underground==box.underground and 'z' in INFO.get(g,{}) and
                    abs(INFO[g]['z']-INFO[n]['z'])<=100 and math.hypot(s.x-box.x,s.y-box.y)<=1]
            if len(hits)==1:
                pairs[n] = hits[0]
        return pairs

    def puzzle_chests(self) -> dict[int,int]:
        pairs = {}
        for n,p in self.spots.items():
            if p.name not in ('关闭故障电网','重启极锥'):
                continue
            a = INFO.get(n,{})
            near = sorted((math.hypot(s.x-p.x,s.y-p.y),k) for k,s in self.spots.items()
                          if k>0 and s.area==p.area and s.underground==p.underground)
            if not near:
                continue
            d,k = near[0]
            b = INFO.get(k,{})
            if self.spots[k].category!='精工' or d>15 or (len(near)>1 and near[1][0]-d<7):
                continue
            if p.underground:
                if not a.get('floor') or a['floor']!=b.get('floor') or d>4:
                    continue
            elif 'z' not in a or 'z' not in b or abs(a['z']-b['z'])>150:
                continue
            pairs[n] = k
        # 排除多个机关指向一只箱子的情况。
        return {n:k for n,k in pairs.items() if list(pairs.values()).count(k)==1}

    def merged_mechanisms(self, chests: bool) -> set[int]:
        if not chests or '精工' not in self.selected:
            return set()
        return self.rewards.keys() - {self.pinned}

    def gap(self, a: int, b: int) -> float:
        p,q = self.spots[a],self.spots[b]
        cost = math.hypot(p.x-q.x,p.y-q.y)
        u,v = INFO.get(a,{}), INFO.get(b,{})
        if 'z' in u and 'z' in v:
            cost += abs(u['z']-v['z']) / 75
        if 'floor' in u and 'floor' in v and u['floor'] != v['floor']:
            cost += 150
        return cost

    def plan(self, candidates: list[int]) -> list[int]:
        # 固定首站，先串起相邻点，再反转能缩短路线的区段。
        todo = candidates[:12]
        if not todo:
            return []
        route = [todo.pop(0)]
        while todo:
            nxt = min(todo, key=lambda n:self.gap(route[-1],n))
            route.append(nxt)
            todo.remove(nxt)
        for _ in range(3):
            for i in range(1,len(route)-1):
                for j in range(i+1,len(route)):
                    a,b,c = route[i-1],route[i],route[j]
                    save = self.gap(a,b)-self.gap(a,c)
                    if j+1<len(route):
                        d = route[j+1]
                        save += self.gap(c,d)-self.gap(b,d)
                    if save > .1:
                        route[i:j+1] = reversed(route[i:j+1])
        return route

    def advance(self, ranked: list[int], distances: dict[int,float], reliable: bool = True) -> None:
        old = self.route[:1]
        self.route = [n for n in self.route if n in distances]
        first = self.route[0] if self.route else None
        if old != self.route[:1]:
            self.best = math.inf
        nearest = ranked[0]
        pinned = self.pinned in distances
        if not self.enabled:
            # 距离几乎相同时保留原目标，避免一两像素的定位误差反复换向。
            if first and not pinned and (not reliable or distances[first]<=distances[nearest]+4):
                ranked = [first]+[n for n in ranked if n!=first]
            self.route = ranked[:3]
        else:
            replan = not first or (pinned and first!=self.pinned)
            if first and not pinned and reliable:
                away = distances[first]-self.best
                # 原路线仍在前方时不抢目标。明显绕远且经过另一处目标时就近重排。
                replan = away>48 or (away>16 and distances[nearest]<=9 and distances[first]>24)
            if replan:
                self.route = self.plan(ranked)
            elif len(self.route)<min(12,len(ranked)):
                self.route = self.plan([first]+[n for n in ranked if n!=first])
        if old != self.route[:1]:
            self.best = math.inf
        if reliable:
            self.best = min(self.best,distances[self.route[0]])

    def targets(self, fix: Fix, hidden: set[int], under: bool, just_deferred: int | None = None,
                *, chests: bool = True) -> list[tuple]:
        key = (frozenset(self.selected),under,self.prefer,self.enabled,chests)
        if key != self.signature:
            self.signature = key
            self.route.clear()
            self.skipped.clear()
        hidden = hidden | self.merged_mechanisms(chests)
        dist = {n:math.hypot(s.x-fix.x,s.y-fix.y) for n,s in self.spots.items()
                if s.underground==under and s.category in self.selected and n not in hidden}
        if not dist:
            self.route.clear()
            return []
        if not (dist.keys() - self.skipped):
            self.skipped.clear()
        available = dist.keys() - self.skipped
        regular = available - self.deferred
        if self.pinned in available:
            regular.add(self.pinned)
        # 同一筛选下常规点位用尽后，延后项仍能组成复核路线。
        pool = regular or available
        if not regular and len(pool)>1:
            pool.discard(just_deferred)
        eligible = {n:d for n,d in dist.items() if n in pool}
        def cost(n: int) -> float:
            return eligible[n] * (.48 if self.prefer and self.spots[n].category=='珍藏' else 1)
        ranked = sorted(eligible,key=cost)
        if self.pinned in eligible:
            ranked.remove(self.pinned)
            ranked.insert(0,self.pinned)
        else:
            self.pinned = None
        self.advance(ranked,eligible,fix.score>=.55)
        order = self.route + [n for n in ranked if n not in self.route and eligible[n]<=162][:36]
        c,s = math.cos(math.radians(fix.angle)),math.sin(math.radians(fix.angle))
        result = []
        for n in order:
            point = self.spots[n]
            dx,dy = point.x-fix.x,point.y-fix.y
            result.append((dist[n],n,dx*c-dy*s,dx*s+dy*c,point.category,point.area))
        return result

    def password(self, fix: Fix, under: bool, hidden: set[int]) -> str:
        locks = [(math.hypot(p.x-fix.x,p.y-fix.y),p.code) for n,p in self.locks.items()
                 if p.underground==under and n not in hidden]
        d,code = min(locks, default=(math.inf,''))
        return code if d <= 22 else ''
