"""Synthetic, independently generated graph fixtures for algorithm regressions.
These examples are unit-test inputs, not research-area data or measurements.
"""
import itertools
import math
import random
import networkx as nx
import pytest
from backend.app.core.graph import Edge,RoadGraph,Scenario
from backend.app.core.dijkstra import dijkstra,threshold_dijkstra
from backend.app.core.astar import astar
from backend.app.core.mclp import Demand,Candidate,coverage_map,greedy
from experiments.sensitivity import exact_small


def fixture(seed):
    rng=random.Random(seed);n={i:(i%4*150.+rng.random(),i//4*180.+rng.random()) for i in range(12)};edges=[]
    for u,v in itertools.permutations(n,2):
        if rng.random()>.23:continue
        for _ in range(2 if rng.random()<.16 else 1):
            a,b=n[u],n[v];m=((a[0]+b[0])/2+rng.uniform(-30,30),(a[1]+b[1])/2+rng.uniform(-30,30))
            length=math.dist(a,m)+math.dist(m,b);e=len(edges)+1
            edges.append(Edge(e,e,u,v,length,length/rng.uniform(1.,19.),(a,m,b),default_blocked=rng.random()<.08))
    g=RoadGraph(n,edges);blocked=frozenset(e.edge_id for e in edges if rng.random()<.15)
    factors={e.edge_id:rng.uniform(.1,1.) for e in edges if rng.random()<.21}
    return g,Scenario(blocked,factors)


def oracle(g,scenario,impedance):
    out=nx.MultiDiGraph();out.add_nodes_from(g.nodes)
    for i,e in g.edges_by_id.items():
        if e.default_blocked or i in scenario.blocked:continue
        w=e.length_m if impedance=='distance' else e.time_s/scenario.factors.get(i,1.)
        out.add_edge(e.u,e.v,key=i,weight=w)
    return out


@pytest.mark.parametrize('seed',range(8))
def test_differential_paths_and_thresholds(seed):
    g,s=fixture(seed)
    for impedance in ('distance','time'):
        nxg=oracle(g,s,impedance)
        for u in g.nodes:
            exact=nx.single_source_dijkstra_path_length(nxg,u,weight='weight')
            for v in g.nodes:
                for solver in (dijkstra,astar):
                    r=solver(g,u,v,impedance,s)
                    assert r.reachable==(v in exact)
                    if not r.reachable:
                        assert r.cost is None and not r.edge_ids;continue
                    assert math.isclose(r.cost,exact[v],rel_tol=1e-12,abs_tol=1e-9)
                    assert r.nodes[0]==u and r.nodes[-1]==v
                    assert len(r.nodes)==len(r.edge_ids)+1
                    for i,(a,b) in zip(r.edge_ids,zip(r.nodes,r.nodes[1:])):
                        assert nxg.has_edge(a,b,i)
                    assert math.isclose(r.cost,math.fsum(nxg.edges[a,b,i]['weight'] for i,(a,b) in zip(r.edge_ids,zip(r.nodes,r.nodes[1:]))),abs_tol=1e-9)
                    assert tuple(r.coords[0])==g.nodes[u] and tuple(r.coords[-1])==g.nodes[v]
        if impedance!='time':continue
        for source in g.nodes:
            for reverse in (False,True):
                for limit in (20.,100.):
                    baseline=nx.single_source_dijkstra_path_length(nxg.reverse(copy=False) if reverse else nxg,source,cutoff=limit,weight='weight')
                    actual=threshold_dijkstra(g,source,limit,s,reverse=reverse)
                    assert actual.keys()==baseline.keys()
                    assert all(math.isclose(actual[i],baseline[i],abs_tol=1e-9) for i in baseline)
    # Check directed inward MCLP independently using one forward search per demand.
    demands=[Demand(str(i),50.+i*2,i,float(i%3)) for i in g.nodes]+[Demand('unmapped',79.,None,None)]
    candidates=[Candidate(i,i,float(i%4)) for i in sorted(g.nodes)[:4]]
    cov,times=coverage_map(g,demands,candidates,100.,s)
    expected={c.id:set() for c in candidates}
    nxg=oracle(g,s,'time')
    for d in demands:
        if d.node is None:continue
        costs=nx.single_source_dijkstra_path_length(nxg,d.node,weight='weight')
        for c in candidates:
            if c.node in costs and costs[c.node]+d.access_s+c.access_s<=100.+1e-9:expected[c.id].add(d.id)
    assert cov==expected
    r=greedy(demands,cov,times,3);_,ex,n,_=exact_small(demands,expected,3)
    assert n==4 and r['covered_population']<=ex+1e-9
    assert r['unsnappable_population']==79


def test_exact_comparator_can_find_greedy_gap():
    # Facility 1 covers four units, 2 and 3 cover three each and are disjoint.
    # Greedy picks 1 then one of (2,3): 5 units; exact chooses (2,3): 6 units.
    demands=[Demand(str(i),1.,None,None) for i in range(6)]
    cov={1:{'0','1','3','4'},2:{'0','1','2'},3:{'3','4','5'}}
    times={i:{j:1. for j in ids} for i,ids in cov.items()}
    greedy_result=greedy(demands,cov,times,2)
    chosen,best,n,_=exact_small(demands,cov,2)
    assert greedy_result['covered_population']==5 and chosen==(2,3) and best==6 and n==3
