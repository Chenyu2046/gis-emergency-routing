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
    visual_buffer_inputs:int=0
    visual_nesting_padding_applied:bool=False

def service_area(graph,center,thresholds,scenario=EMPTY,*,inbound=False,center_access_s=0.,buffer_m=80.):
    thresholds=sorted(set(thresholds))
    if not thresholds or any(not math.isfinite(t) or t<=0 for t in thresholds):raise ValueError('positive finite thresholds required')
    if center_access_s<0:raise ValueError('negative connector cost')
    budget=max(thresholds)-center_access_s
    all_dist=threshold_dijkstra(graph,center,budget,scenario,reverse=inbound) if budget>=0 else {}
    levels=[]
    # Only display geometry is incrementally covered. All network edge and node
    # traversal outputs and costs below are still recomputed exactly per threshold.
    full_visual=set();seen_fractions={};center_point_added=False
    visual_keys={}
    def visual_key(eid):
        if eid not in visual_keys:
            e=graph.edges_by_id[eid]
            visual_keys[eid]=(e.segment_id,min(e.coords,e.coords[::-1]))
        return visual_keys[eid]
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
        # A physical line that is fully reachable stays fully covered for
        # all subsequent larger thresholds. Opposite directed edges can share
        # this visual buffer, never their network information.
        # Canonical coordinates prevent accidental deduplication of different
        # geometries even if a synthetic graph reuses a segment identifier.
        new_pieces=[]
        for eid,sid,frac,line in lines:
            key=visual_key(eid)
            if frac==1. and key not in full_visual:
                full_visual.add(key);new_pieces.append(line)
        for eid,sid,frac,line in lines:
            if visual_key(eid) in full_visual or frac<=seen_fractions.get(eid,0.):continue
            seen_fractions[eid]=frac
            new_pieces.append(line)
        if not lines and center in dist and not center_point_added:
            center_point_added=True
            new_pieces.append(Point(graph.nodes[center]))
        previous=levels[-1].polygon if levels else GeometryCollection()
        padded=False
        if new_pieces:
            buffered=list(shapely.buffer(new_pieces,buffer_m,quad_segs=4))
            if not previous.is_empty:buffered.append(previous)
            polygon=shapely.union_all(buffered)
            # GEOS may leave tiny floating-point differences in topology at a
            # boundary. Use only the same explicit 0.1mm display padding if
            # the union fails to cover the previous level; do not repeatedly
            # round thousands of already-covered vertices unconditionally.
            if not previous.is_empty and not polygon.covers(previous):
                polygon=polygon.buffer(0.0001);padded=True
        else:
            polygon=previous
        levels.append(IsoLevel(limit,dist,lines,list(dist),polygon,len(new_pieces),padded))
    return levels
