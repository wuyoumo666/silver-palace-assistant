"""不读屏，真实控制器与画布使用独立进度目录。"""
from types import SimpleNamespace
from unittest.mock import patch
from preview_ui import create
from task_tracker import Tracker
from atlas_data import BY_ID,INFO,SUPPLEMENT
from quests import QIDS,QUESTS
from locator import Fix,BASE
from dataclasses import replace
from PIL import Image
import json,math

r,g,tmp=create()
p=r.plan
pose=Fix(1248,1691,288,.66)
grid,box=BY_ID['PG1003'],BY_ID['FC1013']
n=QIDS['ER0801']

def labels():
    return [r.cv.itemcget(i,'text') for i in r.cv.find_all() if r.cv.type(i)=='text']

def click(x,y):
    assert r.ui.hit(x,y),(x,y,labels())
    r.press(SimpleNamespace(x=x*r.scale,y=y*r.scale))

def text_event(banner,ts,task=(),reward=(),fix=pose):
    r.apply_text((task,banner,reward),fix,False,ts)

def recognition():
    t=Tracker(p.spots)
    missions=[k for k,q in QUESTS.items() if q.get('role')]
    assert len(missions)==39
    for k in missions:
        title=QUESTS[k]['title']
        assert t.identify([title,'任务完成'],None,False)==k
        assert not t.identify(['任务更新',title],pose,False)
    for bad in [['开箱快乐','尚未完成'],['未完成','开箱快乐'],['任务完成'],['任务已完成 0/3','开箱快乐'],
                ['开箱快乐','饮食之间','任务完成'],['挑战成功','开箱快乐'],['开箱快乐','目标更新'],
                ['开箱快乐','阶段已完成'],['开箱快乐','子任务完成'],['已完成目标','开箱快乐'],
                ['任务完成','不存在的任务'], ['关闭故障电网'],['附近有未关闭故障电网']]:
        assert not t.identify(bad,pose,False),bad
    assert t.identify(['任务完成','靠不住的助手'],pose,False)==QIDS['ER0401']
    for f in (None, Fix(1248,1691,0,.33), Fix(1270,1691,0,.91)):
        assert not t.identify(['故障电网已关闭'],f,False)
    for f in (pose,Fix(1248,1692,122,.62),Fix(1245,1692,121,.66)):
        assert t.identify(['故障电网已关闭'],f,False)==grid
        assert not t.identify(['故障电网已关闭'],f,True)
    # 在实测位置旁模拟另一个电网，不许按上一次选择强行判定。
    s=p.spots[grid]
    twin=Tracker({grid:s,2:replace(s,x=s.x+3)})
    assert not twin.identify(['故障电网已关闭'],pose,False)
    for ts in (1,1.5,2):
        assert not t.feed((['开箱快乐'],['任务完成'],['反应釜晶体 ×20']),pose,False,ts,set())
    assert not t.feed(([],['故障电网已关闭'],[]),pose,False,4,set())
    assert not t.feed(([],['故障电网已关闭'],[]),pose,False,7,set())
    assert t.feed((['开箱快乐'],['任务完成','饮食之间'],['声望 ×200']),pose,False,8,set())[0]==QIDS['AT0502']
    for name,prompt in [('重启极锥','极锥已重启'),('古迹修复','古迹已修复'),('重现街景','街景已复原')]:
        k,s=next((k,s) for k,s in p.spots.items() if s.name==name and not s.underground)
        assert t.identify([prompt],Fix(s.x,s.y,0,.8),False)==k
    k=next(k for k,q in QUESTS.items() if 'bounds' in q and len(t.names.get(q['title'],[]))==1)
    q=QUESTS[k]
    (x,y),(a,b)=q['bounds']
    assert t.identify(['流言收录',q['title']],Fix((x+a)/2,(y+b)/2,0,.8),False)==k
    assert not t.identify(['流言收录',q['title']],Fix(-1,-1,0,.8),False)
    print('PASS 39 mission titles, no update, no pass-by, ambiguous neighbors, occlusion, location offsets, rumor area')

def puzzle_cards():
    r.ui.chests()
    r.manual(pose)
    r.hud=False
    r.live=True
    r.status='已定位'
    r.render()
    assert r.atlas.guide==grid and r.atlas.target==box and '机关完成，去找宝箱  ›' in labels(),labels()
    click(555,260)
    assert '标记电网已关' in labels()
    click(339,292)
    assert r.atlas.guide==grid
    text_event(['故障电网已关闭'],1)
    assert not r.done
    text_event(['故障电网已关闭'],1.5)
    r.render()
    assert not r.done and not r.history and not r.can_defer(box)
    assert r.atlas.guide==grid and r.atlas.target==box and box not in r.inferred
    # 玩家主动确认电网仍可单独记录，并切到宝箱。
    r.confirm(grid)
    r.render()
    assert r.done==[grid] and p.pinned==box and r.atlas.target==box and box not in r.inferred
    assert '电网已关 · 宝箱待开' in labels()
    assert len(p.rewards)==len(p.mechanisms)==47
    assert sum(k in p.grids for k in p.rewards)==33
    print('PASS live paired guide, waits for chest, manual grid still selects chest, all 47 unique suggestions')
    r.manual(pose)
    r.restore(grid)
    missing=real=0
    for k,s in p.spots.items():
        if s.category not in ('解谜','密码箱'):
            continue
        r.under=s.underground
        r.fix=Fix(round(s.x),round(s.y),0,.8)
        r.choose(k)
        r.render()
        if r.atlas.floor:
            assert '图解步骤' in labels(),k
            click(465,271)
        assert r.atlas.guide==k and '图片未找到' not in labels(),(k,labels())
        if s.code:
            assert '密码  '+s.code in labels(),s.code
        if any('位置示意' in label for label in labels()):
            missing+=1
        else:
            real+=1
        for i in r.cv.find_all():
            if r.cv.type(i)=='text' and r.cv.coords(i)[0]>r.p(274):
                l,_,u,_=r.cv.bbox(i)
                assert l>=r.p(274)-2 and u<=r.p(618)+2,(k,r.cv.itemcget(i,'text'),l,u)
    if SUPPLEMENT:
        assert (real,missing)==(156,1)
        assert len(list((BASE/'local-points').glob('*.webp')))==444
    else:
        assert (real,missing)==(152,3)
    assert len(list((BASE/'puzzles').glob('*.webp')))==239
    print(f'PASS all {real+missing} puzzle cards, {real} photos, {missing} position maps, above and below ground, code text and layout')

def live_tasks():
    r.ui.chests()
    r.manual(pose)
    r.live=True
    r.status='已定位'
    for ts in (10,10.5):
        text_event([],ts,['市民差事·开箱快乐','观察四份快递包裹'],['反应釜晶体 ×20'])
    r.render()
    assert not r.done and r.tracker.current==n and r.tracker.step==2
    assert '当前 · 开箱快乐   第 3 步  ›' in labels()
    click(90,445)
    assert '画面识别 · 第 3 步' in labels() and any('下一步' in l for l in labels())
    assert r.book.log.step(n)==0
    text_event(['开箱快乐','任务完成'],11,[],['声望 ×200'])
    r.render()
    assert r.done==[n] and r.tracker.current is None
    assert json.loads(r.history_path.read_text('utf8'))[0][0]==n
    r.save([box],True,'图标消失推测')
    r.confirm(box,'开箱奖励')
    assert len(r.history)==2 and not r.inferred and r.history[1][1]=='开箱奖励'
    r.save([103045,110139],True,'图标消失推测')
    click(227,529)
    click(528,89)
    assert '记录与恢复' in labels() and labels().count('找回')==4
    click(535,125+3*56+25)
    assert r.done==[grid,box] and r.inferred==[103045,110139]
    for ts in (11.5,12):
        text_event(['开箱快乐','任务完成'],ts,[],['声望 ×200'])
    assert r.done==[grid,box]
    click(530,125+2*56+25)
    assert not r.done and box in r.keep and len(r.history)==2
    click(532,145)
    assert r.inferred==[103045] and 110139 in r.keep
    r.save([grid])
    click(210,94)
    assert '手动与导入  1' in labels() and '识别与推测  1' in labels()
    click(538,149)
    assert not r.done and json.loads(g['SAVE'].read_text())==[]
    click(36,31)
    assert r.ui.page=='更多'
    click(36,31)
    assert not r.ui.page
    r.manual(None)
    assert not r.reader and not r.tracker.current and not r.tracker.step
    g['capture'].assert_not_called()
    print('PASS live task, next action, manual step preserved, history source promotion, undo and anti-repeat')

try:
    recognition()
    puzzle_cards()
    live_tasks()
finally:
    r.root.destroy()
    tmp.cleanup()
