"""按地表底图标出的主街中心线。只有共用坐标的路口才相通。"""
import json
import math
from functools import lru_cache
from heapq import heappop, heappush
from locator import BASE, LIBRARY, Fix

Point = tuple[float,float]
Edge = tuple[Point,Point]


def length_of(path: list[Point]) -> float:
    return sum(math.dist(a,b) for a,b in zip(path,path[1:]))


class Roads:
    def __init__(self):
        self.links: dict[Point,dict[Point,float]] = {}
        self.edges: list[Edge] = []
        self.pending = BASE==LIBRARY
        if not self.pending and (BASE/'roads.json').is_file():
            self.connect(json.loads((BASE/'roads.json').read_text('utf8')))

    def connect(self, lines: list[list[int]]) -> None:
        for line in lines:
            points = [(x*4,y*4) for x,y in zip(line[::2],line[1::2])]
            for a,b in zip(points,points[1:]):
                if a==b:
                    continue
                self.edges.append((a,b))
                self.links.setdefault(a,{})[b] = math.dist(a,b)
                self.links.setdefault(b,{})[a] = math.dist(a,b)

    @lru_cache(maxsize=128)
    def nearest(self, point: Point) -> tuple[float,Point,Edge]:
        x,y = point
        best = math.inf
        for a,b in self.edges:
            dx,dy = b[0]-a[0],b[1]-a[1]
            t = ((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy)
            t = min(1,max(0,t))
            foot = a[0]+t*dx,a[1]+t*dy
            d = math.dist(point,foot)
            if d<best:
                best,near,edge = d,foot,(a,b)
        return best,near,edge

    @lru_cache(maxsize=64)
    def towards(self, end: Point) -> dict[Point,Point]:
        # 同一目标的最短路树只建一次。沿途转身或走偏只需重新找脚下的街道。
        _,foot,edge = self.nearest(end)
        next_stop = {}
        queue = [(math.dist(p,foot),p,foot) for p in edge]
        queue.sort()
        while queue:
            cost,node,via = heappop(queue)
            if node in next_stop:
                continue
            next_stop[node] = via
            for other,length in self.links[node].items():
                if other not in next_stop:
                    heappush(queue,(cost+length,other,node))
        return next_stop

    @lru_cache(maxsize=64)
    def path(self, start: Point, end: Point) -> tuple[Point,...]:
        direct = math.dist(start,end)
        if direct>=32 and self.pending:
            from route_plan import streets
            self.pending = False
            self.connect(streets(BASE/'city.png'))
        if not self.edges or direct<32:
            return ()
        d1,first,edge = self.nearest(start)
        d2,last,finish = self.nearest(end)
        # 出发点和目标到路边的短接线没有通行数据，太远时只给直线参考。
        if max(d1,d2)>min(40,direct*.32):
            return ()
        stops = [start,first]
        if edge!=finish:
            tree = self.towards(end)
            if edge[0] not in tree:
                return ()
            options = []
            for node in edge:
                leg = [first,node]
                while node!=last:
                    node = tree[node]
                    leg.append(node)
                options.append(leg)
            stops.extend(min(options,key=length_of)[1:])
        else:
            stops.append(last)
        stops.append(end)
        if length_of(stops)>direct*2.5:
            return ()
        return tuple(stops)

    def directions(self, fix: Fix, end: Point) -> list[Point]:
        path = self.path((fix.x,fix.y),end)
        angle = math.radians(fix.angle)
        c,s = math.cos(angle),math.sin(angle)
        return [((x-fix.x)*c-(y-fix.y)*s,(x-fix.x)*s+(y-fix.y)*c) for x,y in path]
