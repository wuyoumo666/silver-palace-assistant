import sys, json, runpy
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,'outputs')
from capture import capture
from observations import Observer, chest_reward, opening_prompt
from locator import BASE, Locator, nearby, Fix
from PIL import Image, ImageDraw

frames=sorted(Path('work/reward_sample').glob('*_r.png'))
def strip(f):
    return Image.open(f)
hits=[p.name for p in frames if chest_reward(strip(p))]
print(hits)
assert hits==['11770_110107_0_r.png']
yes=strip(frames[-2])
no=strip(frames[-3])
for dy in [-55,-20,23,70]:
    shifted=Image.new('RGB',yes.size)
    shifted.paste(yes,(2,dy))
    assert chest_reward(shifted)
for damage in [(0,148,42,184),(0,195,42,228),(0,0,42,160)]:
    fake=yes.copy()
    ImageDraw.Draw(fake).rectangle(damage,fill='black')
    assert not chest_reward(fake)
print('only reward frame; shifted, single and incomplete rewards PASS')
code=runpy.run_path('outputs/radar.pyw')
Radar=code['Radar']
g=Radar.__init__.__globals__
root=g['tk'].Tk()
root.withdraw()
g['SAVE']=Path('work/verified_progress.json')
g['AUTO']=Path('work/verified_inferred.json')
app=Radar(root)
def reset():
    app.observer=Observer(app.city,app.points)
    app.done=[]
    app.inferred=[]
def feed(i, sec, reward=None, pos='real'):
    p=frames[i]
    frame=Image.open(p.with_name(p.stem[:-2]+'.png'))
    prompt=Image.open(p.with_name(p.stem[:-2]+'_p.png'))
    g['capture']=lambda *args,**kw: (strip(p) if reward is None else reward) if kw else prompt
    with patch('time.monotonic',return_value=sec):
        app.fix=app.locator.locate(frame) if pos=='real' else pos
        app.observe(frame)
reset()
for i,p in enumerate(frames):
    feed(i, int(p.stem.split('_')[0])/100)
assert app.done==[110107], app.done
print('actual single-frame prompt + delayed reward PASS')
elsewhere=Fix(1433,549,99,.75)
for pos in [elsewhere,None]:
    reset()
    feed(-6,100)
    feed(-4,100.2,no,pos)
    feed(-3,102.2,yes,pos)
    feed(-3,102.4,yes,pos)
    assert app.done==[110107] and json.loads(g['SAVE'].read_text())==[110107]
reset()
feed(-2,110)
assert not app.done
feed(-6,120)
feed(-2,126)
assert not app.done
reset()
feed(-6,130,yes)
feed(-2,131,yes)
assert not app.done
print('moving, lost map, duplicate, unarmed, expired and stale rewards PASS')
root.destroy()
