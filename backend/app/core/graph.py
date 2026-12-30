"""Immutable graph and request-scoped (nonmutating) restrictions."""
from dataclasses import dataclass,field
from types import MappingProxyType
from collections import defaultdict
from typing import Mapping
import math
from .topology import topology_views

@dataclass(frozen=True,slots=True)
class Edge:
    edge_id:int
    segment_id:int
    u:int
    v:int
    length_m:float
    time_s:float
    coords:tuple[tuple[float,float],...]
    road_class:str=''
    risk_proxy_level:int=0
    name:str|None=None
    slope_deg:float|None=None
    default_blocked:bool=False
    def __post_init__(self):
        if not (math.isfinite(self.length_m) and self.length_m>0 and math.isfinite(self.time_s) and self.time_s>0):
            raise ValueError('nonpositive/invalid edge weight')
        if len(self.coords)<2:raise ValueError('edge without path geometry')

@dataclass(frozen=True)
class Scenario:
    blocked:frozenset[int]=frozenset()
    factors:Mapping[int,float]=field(default_factory=lambda:MappingProxyType({}))
    def __post_init__(self):
        d={int(k):float(v) for k,v in self.factors.items()}
        if any(not math.isfinite(v) or not 0<v<=1 for v in d.values()):raise ValueError('damage factors must be (0,1]')
        object.__setattr__(self,'factors',MappingProxyType(d));object.__setattr__(self,'blocked',frozenset(self.blocked))

EMPTY=Scenario()
class RoadGraph:
    def __init__(self,nodes:Mapping[int,tuple[float,float]],edges,mode='drive',*,boundary_nodes=()):
        self.mode=mode
        adj=defaultdict(list);rev=defaultdict(list);by={};segments=defaultdict(list)
        edges=sorted(edges,key=lambda e:e.edge_id)
        used={k for e in edges for k in (e.u,e.v)}
        self.nodes=MappingProxyType({i:tuple(nodes[i]) for i in used})
        for e in edges:
            if e.edge_id in by:raise ValueError('duplicate edge id')
            src,dst=self.nodes[e.u],self.nodes[e.v]
            if math.dist(e.coords[0],src)>1e-5 or math.dist(e.coords[-1],dst)>1e-5:raise ValueError('edge direction/geometry mismatch')
            if e.length_m+1e-6<math.dist(src,dst):raise ValueError('edge length violates A* lower bound')
            by[e.edge_id]=e;adj[e.u].append(e);rev[e.v].append(e);segments[e.segment_id].append(e.edge_id)
        self.edges_by_id=MappingProxyType(by)
        self.segment_to_edges=MappingProxyType({s:tuple(ids) for s,ids in segments.items()})
        self.adj=MappingProxyType({i:tuple(adj[i]) for i in self.nodes})
        self.rev_adj=MappingProxyType({i:tuple(rev[i]) for i in self.nodes})
        self.v_max_ms=max((e.length_m/e.time_s for e in edges if not e.default_blocked),default=1.)
        # Actual NetworkX topology library views provide independent connectivity/leaf
        # validation; Dijkstra/A*/MCLP use our immutable adjacency above.
        self.nx_directed,self.nx_undirected,stats=topology_views(
            ((e.edge_id,e.segment_id,e.u,e.v,e.length_m,e.time_s) for e in edges),
            boundary_nodes=boundary_nodes)
        self.topology_stats=MappingProxyType(stats)
    def available(self,e,scenario=EMPTY):
        return not e.default_blocked and e.edge_id not in scenario.blocked
    def iter_edges(self,u,scenario=EMPTY,reverse=False):
        for e in (self.rev_adj if reverse else self.adj).get(u,()):
            if self.available(e,scenario):yield (e.u if reverse else e.v),e
    @staticmethod
    def weight(e,impedance,scenario=EMPTY):
        if impedance=='distance':return e.length_m
        if impedance=='time':return e.time_s/scenario.factors.get(e.edge_id,1.)
        raise ValueError('unknown impedance')
    def heuristic(self,a,t,impedance):
        d=math.dist(self.nodes[a],self.nodes[t])
        return d if impedance=='distance' else d/self.v_max_ms
