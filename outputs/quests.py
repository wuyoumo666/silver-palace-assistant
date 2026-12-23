"""任务编号由网站编号固定换算，与原来的宝箱和采集物分开。"""
import json
import math
from pathlib import Path
from locator import BASE, LIBRARY, Fix

KINDS = ('差事','轶闻','流言')
PHASES = ('序章','第一幕 · 回归','第一幕 · 档案','第二幕 · 案发',
          '第二幕 · 警局','第二幕 · 验真','第四幕 · 车间')
RAW = json.loads((BASE/'quests.json').read_text('utf8'))
if BASE==LIBRARY:
    from public_guides import supplement
    supplement(RAW)
QIDS = {key:-(10**13+int(key,36)) for key in RAW}
QUESTS = {QIDS[key]:dict(data,id=key) for key,data in RAW.items()}


def zones(num:int,step:int) -> list[tuple[float,float]]:
    q = QUESTS[num]
    if 'bounds' in q:
        (a,b),(c,d) = q['bounds']
        return [(a,b),(a,d),(c,d),(c,b)]
    if q['ranges']:
        u,v,r = q['ranges'][min(step,len(q['ranges'])-1)]
        if r is None:
            return []
        return [(u+r*math.cos(j*math.pi/12),v+r*math.sin(j*math.pi/12)) for j in range(24)]
    return []


def close_enough(num:int, fix:Fix, step:int) -> bool:
    q = QUESTS[num]
    if fix.score<.5:
        return False
    if 'bounds' in q:
        (a,b),(c,d) = q['bounds']
        # 定位会四舍五入到整像素，少数流言区域窄于一像素。
        return min(a,c)-.5<=fix.x<=max(a,c)+.5 and min(b,d)-.5<=fix.y<=max(b,d)+.5
    if q['ranges']:
        u,v,r = q['ranges'][min(step,len(q['ranges'])-1)]
    else:
        u,v = q['pos']
        r = 32
    return math.hypot(fix.x-u,fix.y-v)<=(r if r is not None else 32)


def position(num:int, step:int) -> tuple[float,float]:
    q = QUESTS[num]
    ranges = q.get('ranges')
    if ranges:
        return tuple(ranges[min(step,len(ranges)-1)][:2])
    return tuple(q['pos'])


def totals(done:set[int]) -> list[list[int]]:
    remaining = [[0,0,0] for _ in range(12)]
    for n,q in QUESTS.items():
        if n not in done:
            remaining[q['area']][KINDS.index(q['kind'])] += 1
    return remaining


class Journal:
    def __init__(self,path:Path):
        self.path = path
        state = json.loads(path.read_text('utf8')) if path.exists() else {}
        self.phase = state.get('phase',-1)
        self.rep = state.get('rep',-1)
        self.revival = state.get('revival',False)
        self.steps = state.get('steps',{})

    def save(self):
        state = dict(phase=self.phase,rep=self.rep,revival=self.revival,steps=self.steps)
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(state),'utf8')
        temp.replace(self.path)

    def step(self,n:int) -> int:
        q = QUESTS[n]
        return max(0,min(self.steps.get(q['id'],0),len(q.get('steps',()))-1))

    def missing(self,n:int,done:set[int]) -> list[str]:
        q = QUESTS[n]
        if 'bounds' in q:
            return []
        needs = [RAW[k]['title'] for k in q['needs'] if QIDS[k] not in done]
        if self.phase>=0 and self.phase<q['phase']:
            needs.insert(0,PHASES[q['phase']].split(' · ')[1])
        if 0<=self.rep<q['rep']:
            needs.insert(0,f"声望{q['rep']}")
        if q['id']=='AA0501':
            if not self.revival:
                needs.append('死体苏生之谜')
            if 0<=self.phase<5:
                needs.append('验真')
        return needs

    def status(self,n:int,done:set[int]) -> str:
        if n in done:
            return '已完成'
        q = QUESTS[n]
        if 'bounds' in q:
            return '查范围'
        if self.missing(n,done):
            return '缺前置'
        if self.phase<0 or (self.rep<0 and q['rep']):
            return '待核对'
        return '可尝试'

    def following(self,n:int,done:set[int],fix:Fix|None) -> list[int]:
        q = QUESTS[n]
        def score(k:int):
            x,y = position(k,self.step(k))
            return (len(self.missing(k,done)), math.hypot(x-fix.x,y-fix.y) if fix else 0)
        if 'bounds' in q:
            eligible = [k for k,v in QUESTS.items() if v.get('bounds')==q['bounds'] and k!=n]
        else:
            eligible = [k for k,v in QUESTS.items() if v.get('needs') and v['needs'][-1]==q['id']]
        return sorted((k for k in eligible if k not in done),key=score)
