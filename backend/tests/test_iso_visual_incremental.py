"""Explicit hand-graph fixtures, not real GIS data. Incremental display does not alter graph semantics."""
import math
import shapely
from backend.app.core.graph import Edge,RoadGraph
from backend.app.core.isochrone import service_area

def make_edge(eid,sid,u,v,coords,t):
    l=sum(math.dist(a,b) for a,b in zip(coords,coords[1:]))
    return Edge(eid,sid,u,v,l,t,tuple(coords))

def test_reverse_full_physical_buffer_reused_but_directed_lines_kept():
    n={0:(0.,0.),1:(100.,0.)}
    g=RoadGraph(n,[make_edge(1,1,0,1,[n[0],n[1]],10.),make_edge(2,1,1,0,[n[1],n[0]],10.)])
    levels=service_area(g,0,[5,10,15,30],buffer_m=5.)
    assert [len(x.reached_lines) for x in levels]==[1,1,2,2]
    assert [x.visual_buffer_inputs for x in levels]==[1,1,0,0]
    assert [line[2] for line in levels[0].reached_lines]==[.5]
    assert all(levels[i+1].polygon.covers(levels[i].polygon) for i in range(3))
    assert levels[-1].polygon.equals_exact(levels[1].polygon,0.)
    # Independent direct-display union from every actual retained directed line.
    for l in levels:
        want=shapely.union_all(shapely.buffer([x[3] for x in l.reached_lines],5.,quad_segs=4))
        assert l.polygon.buffer(.001).covers(want) and want.buffer(.001).covers(l.polygon)

def test_different_curves_are_not_collapsed_by_shared_segment_identifier():
    # Synthetic graph deliberately gives two same-endpoint, same-segment
    # directions distinct line shapes. Deduplication must be geometric.
    n={0:(0.,0.),1:(100.,0.)}
    g=RoadGraph(n,[make_edge(1,1,0,1,[n[0],(50.,40.),n[1]],10.),make_edge(2,1,1,0,[n[1],n[0]],10.)])
    l=service_area(g,0,[30],buffer_m=5.)[0]
    assert len(l.reached_lines)==2 and l.visual_buffer_inputs==2
    want=shapely.union_all(shapely.buffer([x[3] for x in l.reached_lines],5.,quad_segs=4))
    assert l.polygon.symmetric_difference(want).area<.001

def test_center_access_empty_then_point_then_partial_service_geometry():
    n={0:(0.,0.),1:(100.,0.)}
    g=RoadGraph(n,[make_edge(1,1,0,1,[n[0],n[1]],10.)])
    levels=service_area(g,0,[2,5,7,15],center_access_s=5.,buffer_m=5.)
    assert levels[0].polygon.is_empty and not levels[0].distances
    assert levels[1].reached_nodes==[0] and len(levels[1].reached_lines)==0
    assert levels[1].polygon.area>0 and levels[1].visual_buffer_inputs==1
    assert levels[2].reached_lines[0][2]==.2 and levels[2].polygon.covers(levels[1].polygon)
    assert levels[3].polygon.covers(levels[2].polygon)
