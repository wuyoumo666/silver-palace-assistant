"""在实测出发点、广场和实际宝箱点之间回放街道指引。"""
import math
from unittest.mock import patch
from preview_ui import create
from locator import Fix
from island import WIDTH, Island
from roads import Roads,length_of


def check_network():
    roads = Roads()
    assert len(roads.edges)==len({frozenset(edge) for edge in roads.edges})
    assert all(a!=b and b in roads.links[a] and a in roads.links[b] for a,b in roads.edges)
    assert roads.towards((2081,490)).keys()==roads.links.keys()
    # 环形广场西口到东口的直线穿过雕像，路线必须沿外圈走。
    start,end = (1268,1268),(1512,1292)
    path = roads.path(start,end)
    assert path and length_of(path)>math.dist(start,end)
    for a,b in zip(path,path[1:]):
        for i in range(11):
            point = tuple(x+(y-x)*i/10 for x,y in zip(a,b))
            assert math.dist(point,(1384,1296))>90,point
    assert not roads.path((0,0),end) and not roads.path((1511,1293),end)
    assert not roads.path(start,(0,0))
    print('PASS connected streets, roundabout, near target and off-network fallback')


def check_guide():
    r,g,tmp = create()
    try:
        r.ui.chests()
        chests = [(s.x,s.y) for n,s in r.plan.spots.items() if n>0 and not s.underground]
        for start in [(2081,490),(2065,752),(1270,1711),(1378,532),(1248,1691),(1173,1557),(2093,1125)]:
            count = 0
            for end in chests:
                path = r.roads.path(start,end)
                if not path:
                    continue
                count += 1
                assert path[0]==start and path[-1]==end
                assert math.dist(start,end)-.01<=length_of(path)<=math.dist(start,end)*2.5
                assert all(a==b or a in r.roads.links[b] for a,b in zip(path[2:-3],path[3:-2]))
            assert count>len(chests)//2
            print('street paths',start,count,'of',len(chests))
        r.manual(Fix(2081,490,0,.62))
        r.choose(102001)
        r.render()
        assert r.boxes[0][1]==102001 and r.walk
        total,dx,dy = r.next_turn()
        assert dx<0 and dy==0 and total>r.boxes[0][0]
        assert r.describe(r.boxes[0]).startswith('向左  沿街')
        # 地图路线使用固定金色，独立于深浅主题的文字颜色。
        assert any(r.cv.itemcget(i,'fill')=='#f0cc7c' and not r.cv.itemcget(i,'dash')
                   for i in r.cv.find_all() if r.cv.type(i)=='line')
        r.live,r.status = True,'已定位'
        r.play.focus(42)
        with patch.object(r.guide,'show') as show:
            r.fix = Fix(2081,490,90,.62)
            r.render()
            text,x,y = show.call_args.args
            assert '沿街' in text and abs(x)<.001 and y<0
            r.fix = Fix(2056,490,0,.7)
            r.render()
            assert r.next_turn()[1:]==(0,34)
            assert length_of(r.walk)<total
            r.fix = Fix(2056,524,0,.7)
            r.render()
            assert r.next_turn()[1:]==(20,28)
            island = Island(1.5)
            picture = island.map_image(r,r.boxes[:3])
            assert picture.size==(486,210)
            assert picture.width+2*island.p(14)==island.p(WIDTH)
            picture.save(tmp.name+'/map.png')
            r.plan.enabled = False
            r.render()
            assert not r.walk and '直线' in show.call_args.args[0]
            r.plan.enabled,r.under = True,True
            r.render()
            assert r.boxes and not r.walk
        assert not r.done and not r.inferred
        g['capture'].assert_not_called()
        print('PASS field start, real chest, turn, rotated arrow, rerouting, map and underground')
    finally:
        r.root.destroy()
        tmp.cleanup()


if __name__=='__main__':
    check_network()
    check_guide()
