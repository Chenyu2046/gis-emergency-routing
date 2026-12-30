"""Custom heap-based shortest path; no graph search library."""
from dataclasses import dataclass
import heapq,math,time
from .graph import RoadGraph,Scenario,EMPTY

@dataclass
class SearchResult:
    distances:dict[int,float]
    previous:dict[int,int]
    expanded:int
    elapsed_ms:float

def search(graph:RoadGraph, source:int, target:int|None=None, impedance='time', scenario:Scenario=EMPTY, *, reverse=False, cutoff=math.inf, use_astar=False)->SearchResult:
    if source not in graph.nodes:raise ValueError('source absent from mode graph')
    if target is not None and target not in graph.nodes:raise ValueError('target absent from mode graph')
    if impedance not in ('time','distance') or cutoff<0:raise ValueError('invalid search parameter')
    if use_astar and (target is None or reverse):raise ValueError('A* requires a forward destination')
    nodes=graph.nodes
    is_time=impedance=='time'
    if use_astar:
        goal=nodes[target]
        if is_time:
            vmax=graph.v_max_ms
            def h(n):return math.dist(nodes[n],goal)/vmax
        else:
            def h(n):return math.dist(nodes[n],goal)
    else:
        def h(n):return 0.
    # Traverse immutable adjacency directly: avoid yielding a temporary
    # (neighbor, edge) tuple, repeated method dispatch and weight mode tests.
    # Retain exact edge order, arithmetic, heap tie order and scenario rules.
    adjacency=graph.rev_adj if reverse else graph.adj
    blocked=scenario.blocked
    factor=scenario.factors.get
    pop,push=heapq.heappop,heapq.heappush
    infinity=math.inf
    started=time.perf_counter()
    tentative={source:0.};previous={};settled={}
    q=[(h(source),0.,source)]
    while q:
        _,g,u=pop(q)
        if u in settled or g!=tentative[u]:continue
        if g>cutoff:
            if not use_astar:break
            continue
        settled[u]=g
        if u==target:break
        for e in adjacency[u]:
            if e.default_blocked or e.edge_id in blocked:continue
            v=e.u if reverse else e.v
            if v in settled:continue
            new=g+(e.time_s/factor(e.edge_id,1.) if is_time else e.length_m)
            if new<=cutoff and new<tentative.get(v,infinity):
                tentative[v]=new;previous[v]=e.edge_id
                push(q,(new+h(v),new,v))
    return SearchResult(settled,previous,len(settled),(time.perf_counter()-started)*1000)

@dataclass(frozen=True)
class PathResult:
    reachable:bool
    cost:float|None
    network_distance_m:float|None
    network_time_s:float|None
    nodes:tuple[int,...]
    edge_ids:tuple[int,...]
    coords:tuple[tuple[float,float],...]
    expanded_nodes:int
    elapsed_ms:float

def path(graph,source,target,impedance='time',scenario=EMPTY,*,use_astar=False):
    r=search(graph,source,target,impedance,scenario,use_astar=use_astar)
    if target not in r.distances:return PathResult(False,None,None,None,(),(),(),r.expanded,r.elapsed_ms)
    edges=[];nodes=[target];pos=target
    while pos!=source:
        e=graph.edges_by_id[r.previous[pos]]
        if e.v!=pos:raise RuntimeError('broken predecessor')
        edges.append(e);pos=e.u;nodes.append(pos)
    edges.reverse();nodes.reverse()
    coords=[graph.nodes[source]]
    for e in edges:coords.extend(e.coords[1:])
    dist=math.fsum(e.length_m for e in edges)
    secs=math.fsum(graph.weight(e,'time',scenario) for e in edges)
    return PathResult(True,r.distances[target],dist,secs,tuple(nodes),tuple(e.edge_id for e in edges),tuple(coords),r.expanded,r.elapsed_ms)
