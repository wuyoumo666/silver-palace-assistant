"""按晚间现场的相对站位、读数与时序核对记账和反例。只在内存中运行。"""
from dataclasses import replace
import json

from test_field_offsets import EMPTY, GAP, OPEN, Rows, check, paid, pose
from atlas_data import BY_ID, INFO
from explore import Planner
from locator import BASE, Fix
from task_tracker import BASIC, HIGH, HIGH_SAFES, PRECIOUS, STANDARD, Tracker, chest_loot, reputation_gain


def festival(t: Tracker) -> None:
    n = BY_ID['SK1102']
    s = t.festivals[n]
    p = pose(s,4,-1,.64)
    start = [(0,pose(s,10,0),EMPTY),(.24,pose(s,7,-1),EMPTY)]
    fade = [[],['LEVEL'],[r'《爷品体巧',r'\ 1000',r'万物疖C5i一一\ 2 一'],[]]
    full = paid(BASIC)
    first = start+[(.48,p,fade)]
    check(t,first)
    w = t.festival_watch
    assert w and w.paid==10.48 and w.reads==0
    pay = [(.72,pose(s,1,0),full),(.94,pose(s,-2,-2),full)]
    check(t,first+pay,n,tier=0,tier_at=.72)
    check(t,first+pay[:1],tier=0,tier_at=.72)
    check(t,start[:1]+[(.48,p,fade)]+pay)
    check(t,start+[(.48,pose(s,9,0),fade)]+pay)
    for wrong in (paid(STANDARD),paid(PRECIOUS),[[],[],['盎司×1999'],[]]):
        check(t,first+[(.6,p,wrong)]+pay)
    check(t,first+pay,tier=1,tier_at=.48)
    wait = first+[(.48+i*.5,p,fade) for i in range(1,6)]
    check(t,wait+[(3.2,p,full),(3.49,p,full)])
    print('PASS festival fade starts the 3s window once, needs two numeric reads, wrong tier rejected')


def locks(t: Tracker) -> None:
    for box,lock,amounts in (('BC1107','SF1106',BASIC),('FC0201','SF0201',STANDARD)):
        n,k = BY_ID[box],BY_ID[lock]
        s = t.chests[n]
        outside,edge,inside = [pose(s,x,0) for x in (10,7,1)] if amounts==BASIC else [
            pose(s,0,y) for y in (10,7,1)]
        assert t.near_lock(edge,False) is None and t.near_lock(inside,False)==k
        path = [(0,edge,OPEN),(.25,inside,EMPTY),(.5,outside,EMPTY),(.75,inside,paid(amounts))]
        check(t,path,n)
        assert not t.crossed((n,),10,10.75,button=True)
        assert t.crossed((n,),10,10.75)==(amounts==STANDARD)
        check(t,[(0,inside,EMPTY),(.2,inside,EMPTY),(.4,inside,paid(amounts)),(.6,inside,paid(amounts))])
        check(t,path[:2]+[(.45,inside,paid(PRECIOUS))]+path[2:])
    for kind,other in (('精工','保险箱'),('珍藏','密码箱'),('珍藏','保险箱'),('基础','精工'),('精工','基础')):
        a = replace(s,category=kind)
        b = replace(a,category=other,x=a.x+13)
        pair = Tracker({1:a,2:b})
        p = pose(a,0,0)
        assert not pair.feed(OPEN,p,False,10,set())
        pair.record_position(pose(a,7,0),10.2)
        assert pair.crossed((1,),10,10.4,button=True)
        assert not pair.feed(paid({'基础':BASIC,'精工':STANDARD,'珍藏':PRECIOUS}[kind]),p,False,10.4,set())
    for kind,other in (('基础','保险箱'),('基础','密码箱'),('精工','密码箱')):
        for distance in (12,12.01):
            a = replace(s,category=kind)
            b = replace(a,category=other,x=a.x+distance)
            pair = Tracker({1:a,2:b})
            pair.record_position(pose(a,-4,0),10)
            pair.record_position(pose(a,6,0),10.2)
            assert pair.crossed((1,),10,10.2,button=True)==(distance>12)
            assert pair.crossed((1,),10,10.2)==(distance>12 or kind=='精工')
    print('PASS overlap and reentry after prompt, no passive neighbor route, same tier and other boxes rejected')


def amounts(t: Tracker) -> None:
    for digits in (100,200,400,1060,2060,4060):
        assert chest_loot(['盎司',f'×{digits}'])=={'盎司':None}
        assert chest_loot([f'盎司×{digits}','盎司×2000'])=={'盎司':2000}
    for digits in (1000,2000,4000,1500,999,2050,4010,10000):
        assert chest_loot([f'盎司×{digits}'])=={'盎司':digits}
    assert chest_loot(['声望×200','反应釜晶体×100'])=={'声望':200,'晶体':100}
    for kind,good,wrong,noise in (('基础',BASIC,2000,100),('精工',STANDARD,1000,200),('珍藏',PRECIOUS,2000,4060)):
        s = replace(t.chests[BY_ID['LC0102']],category=kind)
        single = Tracker({1:s})
        p = pose(s,3,2,.51)
        start = [(0,p,OPEN),(.19,replace(p,score=.57),OPEN)]
        partial = [[],[],[f'盎司×{noise}'],[]]
        check(single,start+[(.5,p,partial),(.75,p,paid(good))],1)
        for value in (wrong,1999):
            check(single,start+[(.5,p,[[],[],[f'盎司×{value}'],[]]),(.75,p,paid(good))])
        for dx,score,expected in ((6,.50,1),(6,.49,None),(7,.59,None),(8,.60,1)):
            check(single,[(0,pose(s,dx,0,score),OPEN),(.2,p,paid(good))],expected)
        for dx in (4,11):
            pair = Tracker({1:s,2:replace(s,x=s.x+dx,category='基础')})
            check(pair,start+[(.5,p,paid(good))])
        for other in ('基础','精工','保险箱','密码箱'):
            pair = Tracker({1:s,2:replace(s,x=s.x+13,category=other)})
            assert not pair.feed(OPEN,pose(s,6,0,.59),False,10,{2}) and not pair.chest
    p = pose(s,3,2,.55)
    blur = [[],[],['反应釜晶体×20','盎司×4060','声望×40'],[]]
    check(single,[(0,p,EMPTY),(.2,p,EMPTY),(.5,None,paid(PRECIOUS)),(.75,p,blur)],1,tier=2,tier_at=.75)
    print('PASS 6px low-score button, three tiers, noisy ounce digits retained as unknown, true conflicts rejected')


def extra_digit() -> None:
    import numpy as np
    from offline_ocr import reward_text
    scores = np.eye(9,dtype=np.float32)[[1,2,3,4,5,0,5,0,5,6]]
    assert reward_text('盗司x20002',scores)=='盎司x20002'
    scores[-1] *= .41
    assert reward_text('盗司x20002',scores)=='盎司'
    assert chest_loot(['盎司x20002'])=={'盎司':20002}
    for digits in ('10000','2000','4000','21345'):
        assert reward_text('盎司x'+digits,scores)=='盎司x'+digits
    print('PASS low-confidence fifth digit only, real five-digit amounts and other conflicts retained')


def safe_exit(t: Tracker) -> None:
    for label in ('声 望 值 20','声望值《 。20','声望值+20','声望值礻20','望值+20'):
        assert reputation_gain([label,'610/6200'])==20
    for label in ('声望值 2565/5875','声望值 20／6200','声望值+200','声望值-20','声望值 30','声望值 10.2'):
        assert reputation_gain([label]) is None
    n = BY_ID['SF1106']
    s = t.safes[n]
    p = pose(s,-3,2,.79)
    back = GAP+[(1.25,p,EMPTY)]
    food = [[],[],['葡萄干×1'],[]]
    delay = [(1.25+i*.5,p,food if i>=6 else EMPTY) for i in range(1,8)]
    rows = food[2]+paid(STANDARD)[2][:-1]
    start = back+delay+[(5.,p,[[],[],rows,[]])]
    end = [(5.2,p,[[],['声望值《。20','620/6200'],rows[1:],[]])]
    check(t,start)
    assert not t.lock and not t.chest and not t.parts
    check(t,start+end,n)
    check(t,start+end,done=(n,))
    check(t,start+end,under=True)
    check(t,start+end,tier=2,tier_at=5.)
    check(t,start+[(5.2,p,[[],['声望值 20/6200'],rows,[]])])
    check(t,start+[(5.1,p,[[],['声望值 40'],rows,[]])]+end)
    for kind in ('精工','保险箱','解谜'):
        pair = Tracker({n:s,1:replace(s,category=kind,x=s.x+18)})
        check(pair,start+end,done=(1,))
    check(t,GAP+[(1.25,None,EMPTY)]+start[4:]+end,n)
    check(t,back+[(1.4,None,EMPTY)]+start[4:]+end)
    for f in (pose(s,10,0),replace(p,score=.59)):
        check(t,GAP+[(1.25,f,EMPTY)]+start[4:]+end)
    for interrupt in (OPEN,[[],[],[],['交谈']],paid(BASIC),paid(PRECIOUS),[[],['挑战失败'],[],[]]):
        check(t,back+[(1.4,p,interrupt)]+start[4:]+end)
    for kind in ('包裹','节庆箱'):
        idle = Tracker({n:s,1:replace(s,category=kind,x=s.x-10)})
        check(idle,start+end,n)
    cash = [[],[],rows[1:3]+['声望×20'],[]]
    for earlier,later in (([[],[],rows[3:],[]],cash),([[],['声望值20'],[],[]],[[],[],rows,[]])):
        check(t,back+[(1.5,p,earlier)]+delay+[(5.,p,later),(5.2,p,later)])
        check(t,back+[(1.5,p,later),(1.7,p,later),(1.9,p,earlier)],n)
        check(t,back+[(1.5,p,later),(1.9,p,earlier)])
    adjacent = BY_ID['BC1107']
    q = pose(t.chests[adjacent],1,-1)
    check(t,back+[(1.4,q,OPEN),(1.6,q,paid(BASIC))],adjacent)
    check(t,back)
    t.record_position(pose(s,10,0),11.4)
    for at in (11.6,11.8):
        assert not t.feed(paid(STANDARD),p,False,at,set())
    print('PASS safe exit with food, banner gain, interruptions and intervening movement, no active lock')


def safe_map(t: Tracker) -> None:
    for n,s in t.safes.items():
        p = pose(s,2,-1)
        amounts = HIGH if n in HIGH_SAFES else STANDARD
        full = paid(amounts)
        start = GAP+[(1.25,p,EMPTY)]
        pair = [(1.5,p,full),(1.7,p,full)]
        if s.underground or INFO.get(n,{}).get('ambiguous'):
            check(t,start+pair,under=s.underground)
            continue
        check(t,start+pair,n)
        check(t,start+pair[:1])
        check(t,start[3:]+pair)
        check(t,GAP[:2]+start[3:]+pair)
        partial = [[],[],[row for row in full[2] if not row.endswith('×2')],[]]
        check(t,start+[(1.5,p,partial),(1.7,p,partial)])
        delay = [(1.25+i*.5,p,EMPTY) for i in range(1,14)]
        check(t,start+delay+[(7.85,p,full),(8.25,p,full)],n)
        check(t,start+delay+[(7.85,p,full),(8.26,p,full)])
        if n in HIGH_SAFES:
            for kind in ('珍藏','密码箱','保险箱'):
                check(Tracker({n:s,1:replace(s,category=kind,x=s.x+18)}),start+pair)
    print('PASS safe map',len(t.safes),'sites, 7s, one read, missing books, high-tier neighbors and underground')


def parcel(t: Tracker) -> None:
    n = BY_ID['LP0018']
    p = pose(t.street[n],-5,1,.75)
    start = [(0,p,EMPTY),(.25,p,EMPTY)]
    food = ['盎司','×10000','焦吐司×1']
    def reward(*lines: str) -> Rows:
        return [[],[],list(lines),[]]
    first = start+[(.5,p,reward('盎司',r'\]0000')),(.75,p,reward(*food))]
    for name in ('迷失包裹','已获得迷失包裏','学迷失包里'):
        for count in ('×1',r'\ 1','x 1'):
            check(t,first+[(1.5,p,reward(*food,name,count))],n)
    check(t,first+[(1.5,p,reward(*food,'迷失包裹×1'))],n)
    check(t,first)
    check(t,first+[(3.46,p,reward(*food,'迷失包裹','×1'))])
    check(t,start+[(.5,p,reward('焦吐司×1')),(.75,p,reward('迷失包裹','×1'))],n)
    pick = reward('迷失包裹×1')
    for wrong in (['任务','迷失包裹','x1'],['迷失包裹',r'\ 2'],['迷失包裹','x10'],
                  ['迷失包裹','×1','0'],['迷失包裹','×1/3'],['寻找迷失包裹','x1']):
        check(t,start+[(.5,p,reward(*food,*wrong)),(.75,p,pick)])
    check(t,first+[(1.5,p,reward(*food,'迷失包裹','其他物品','×1'))])
    for amounts in (BASIC,STANDARD,PRECIOUS):
        for label in paid(amounts)[2][:2]+paid(amounts)[2][-1:]:
            check(t,start+[(.5,p,reward(label)),(.75,p,pick)])
            check(t,start+[(.5,p,reward(label,'迷失包裹','×1'))])
    check(t,first+[(1.5,p,pick)],tier=0,tier_at=.75)
    print('PASS parcel companion reward and split quantity, task, fraction, stale and all chest tiers rejected')


def parcel_grace(t: Tracker) -> None:
    n = BY_ID['LP0105']
    p = pose(t.street[n],-2,1,.68)
    pick = [[],[],['迷失包裹×1'],[]]
    for bad in (None,replace(p,score=.42),replace(p,score=.54)):
        path = [(0,p,EMPTY),(.35,bad,EMPTY),(.75,bad,EMPTY),(1.02,bad,EMPTY)]
        check(t,path+[(1.2,p,pick)],n)
        check(t,path+[(1.21,p,pick)])
        check(t,path+[(1.1,bad,EMPTY),(1.2,p,pick)])
        check(t,path+[(1.1,bad,pick),(1.2,p,pick)])
        check(t,path+[(1.2,replace(p,score=.59),pick)])
    print('PASS parcel grace 1.2s, weak or missing fix, fourth miss and late recovery rejected')


def puzzles(t: Tracker) -> None:
    for key,title,description in (('RR0102','0 占 迹 修 复','寻找散落的古迹碎片，让古迹恢复如初'),
                                  ('SS0702','重现街影','使用液银操控，将散落在附近的物品放回原位')):
        n = BY_ID[key]
        s = t.spots[n]
        near = pose(s,10,0)
        far = Fix(s.x+16,s.y,0,.7)
        good = paid(STANDARD)
        for text in ([title],[description],[description[:-4],description[-4:]]):
            label = [text,[],[],[]]
            path = [(0,near,label),(.3,near,label),(.6,far,label),(.9,far,good)]
            check(t,path)
            check(t,path+[(1.2,far,[[],[],['反应釜晶体×10','盎司×200','声望×20'],[]])],n)
            check(t,[(0,far,label),(.3,far,label)]+path[2:]+[(1.2,far,good)])
            check(t,path[:2]+[(.6,pose(s,17,0),label),(.9,near,good),(1.2,near,good)])
            for kind in ('精工','保险箱','密码箱','解谜'):
                pair = Tracker({n:s,1:replace(s,category=kind,x=s.x-18)})
                check(pair,path+[(1.2,far,good)],done=(1,))
            for value in (1000,4000,2030):
                check(t,path+[(1.2,far,[[],[],[f'盎司×{value}'],[]]),(1.5,far,good)])
        for row in ('前往'+s.name,s.name+'失败',s.name[:2]+'任务'):
            label = [[row],[],[],[]]
            check(t,[(0,near,label),(.3,near,label),(.6,near,good),(.9,near,good)])
    print('PASS puzzle title and objective, 12/16px, two missing frames, 18px same-tier guard and wrong digits')


if __name__=='__main__':
    data = json.loads((BASE/'chests.json').read_text('utf8'))['points']
    tracker = Tracker(Planner(data).spots)
    festival(tracker)
    locks(tracker)
    amounts(tracker)
    extra_digit()
    safe_exit(tracker)
    safe_map(tracker)
    parcel(tracker)
    parcel_grace(tracker)
    puzzles(tracker)
