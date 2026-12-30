from dataclasses import dataclass
from shapely.geometry import LineString,Point,GeometryCollection
import shapely
from shapely.ops import substring,unary_union
from .dijkstra import threshold_dijkstra
from .graph import EMPTY
import math

@dataclass
class IsoLevel:
    threshold_s:float
    distances:dict
    reached_lines:list
    reached_nodes:list
    polygon:object

def service_area(graph,center,thresholds,scenario=EMPTY,*,inbound=False,center_access_s=0.,buffer_m=80.):
    thresholds=sorted(set(thresholds))
    if not thresholds or any(not math.isfinite(t) or t<=0 for t in thresholds):raise ValueError('positive finite thresholds required')
    if center_access_s<0:raise ValueError('negative connector cost')
    budget=max(thresholds)-center_access_s
    all_dist=threshold_dijkstra(graph,center,budget,scenario,reverse=inbound) if budget>=0 else {}
    levels=[]
    for limit in thresholds:
        available=limit-center_access_s
        dist={n:d for n,d in all_dist.items() if d<=available}
        lines=[]
        for u,du in dist.items():
            remaining=available-du
            if remaining<=0:continue
            for v,e in graph.iter_edges(u,scenario,reverse=inbound):
                w=graph.weight(e,'time',scenario)
                frac=min(1.,remaining/w)
                if frac<=0:continue
                line=LineString(e.coords[::-1] if inbound else e.coords)
                if frac<1:line=substring(line,0,frac,normalized=True)
                if line.geom_type!='LineString' or line.length==0:continue
                lines.append((e.edge_id,e.segment_id,frac,line))
        # Buffer geometry is explicitly a visual proxy, not a coverage calculation.
        pieces=[x[3] for x in lines]
        if not pieces and center in dist:pieces=[Point(graph.nodes[center])]
        # Avoid noding the entire large road network before buffering. Buffer each
        # reachable line first, then dissolve with vectorized GEOS union. This is
        # a visualization proxy; 4 quadrant segments are sufficient at 80m.
        polygon=shapely.union_all(shapely.buffer(pieces,buffer_m,quad_segs=4)) if pieces else GeometryCollection()
        if levels and not levels[-1].polygon.is_empty:
            # GEOS rounding on buffered arc vertices can leave sub-millimetre slivers.
            # A 0.1 mm outward tolerance guarantees visual nesting, never coverage.
            polygon=polygon.union(levels[-1].polygon).buffer(0.0001)
        levels.append(IsoLevel(limit,dist,lines,list(dist),polygon))
    return levels
