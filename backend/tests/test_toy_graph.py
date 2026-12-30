import math
import pytest
from concurrent.futures import ThreadPoolExecutor
from backend.app.core.dijkstra import dijkstra,threshold_dijkstra
from backend.app.core.astar import astar
from backend.app.core.graph import Edge,RoadGraph,Scenario
from backend.app.core.isochrone import service_area
from backend.app.core.mclp import coverage_map,greedy,mclp,Demand,Candidate

def test_time_and_distance(toy):
    g,_,_=toy
    for fn in (dijkstra,astar):
        a=fn(g,0,6,'time');assert a.network_time_s==62 and a.network_distance_m==580 and a.nodes==(0,1,3,5,6)
        b=fn(g,0,6,'distance');assert b.network_distance_m==570 and b.network_time_s==89 and b.nodes==(0,2,4,6)

def test_oneway_and_same_node(toy):
    g,_,_=toy
    for fn in (dijkstra,astar):
        a=fn(g,1,2);assert not a.reachable and a.cost is None and not a.edge_ids
        assert fn(g,2,1).cost==25
        same=fn(g,1,1);assert same.reachable and same.cost==0 and same.nodes==(1,)

def test_blocking_restore_parallel(toy):
    g,_,_=toy;s=Scenario(frozenset({3}))
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures=[pool.submit(astar,g,0,6,'time',s if i%2 else Scenario()) for i in range(16)]
    assert [r.result().cost for r in futures]==[62,69]*8
    b=dijkstra(g,0,6,'time',s);assert b.network_distance_m==640 and b.cost==69 and 3 not in b.edge_ids
    assert dijkstra(g,0,6).cost==62
    assert not astar(g,0,6,'time',Scenario(frozenset({1,2}))).reachable

def test_damage(toy):
    g,_,_=toy
    s=Scenario(factors={3:.45})
    assert astar(g,0,6,'time',s).cost==69
    assert astar(g,0,6,'time').cost==62
    with pytest.raises(ValueError):Scenario(factors={3:0})
    with pytest.raises(ValueError):Scenario(factors={3:1.1})

def test_isochrone_fraction(toy):
    g,_,_=toy
    z=service_area(g,0,[40,60])
    assert set(z[0].distances)=={0,1,2,3,4}
    fractions={e[0]:e[2] for e in z[0].reached_lines}
    for i,v in {7:.5,8:5/22,9:5/54,4:25/52,6:20/25}.items():assert math.isclose(fractions[i],v)
    assert z[1].polygon.covers(z[0].polygon)
    a=service_area(g,1,[10],inbound=True)[0]
    edge=next(r for r in a.reached_lines if r[0]==1)
    assert tuple(edge[3].coords[0])==g.nodes[1], 'inbound geometry starts at destination'

def test_inbound_coverage(toy):
    g,d,c=toy
    cov,times=coverage_map(g,d,c,25)
    assert cov=={1:{'0','1','2'},2:{'0','2'},4:{'2','4'}}
    r=greedy(d,cov,times,2)
    assert r['selected']==[1,4] and r['covered_population']==390 and r['total_population']==670
    assert math.isclose(r['coverage_rate_pct'],100*390/670)
    assert set(threshold_dijkstra(g,1,25,reverse=False))=={1,3}
    assert r['rounds'][0]['marginal_population']==300 and r['rounds'][1]['marginal_population']==90

def test_connectors_unsnappable_and_ties(toy):
    g,_,_=toy;d=[Demand('a',10,2,1.),Demand('b',20,2,0.),Demand('c',5,None,None)]
    c=[Candidate(1,1,0.)];r=mclp(g,d,c,1,25)
    assert r['covered_ids']=={'b'} and r['total_population']==35 and r['covered_population']==20 and r['unsnappable_population']==5
    assert mclp(g,[Demand('x',0,1,0.)],c,1,25)['coverage_rate_pct'] is None
    with pytest.raises(ValueError):mclp(g,d,c,2,25)

def test_parallel_edge_identity():
    n={1:(0.,0.),2:(10.,0.)};edges=[Edge(1,1,1,2,10,3,(n[1],n[2])),Edge(2,2,1,2,10,2,(n[1],n[2]))]
    g=RoadGraph(n,edges)
    assert astar(g,1,2).edge_ids==(2,)
    assert astar(g,1,2,'time',Scenario(frozenset({2}))).edge_ids==(1,)
    with pytest.raises(ValueError):g=RoadGraph(n,[Edge(1,1,1,2,5,4,(n[1],n[2]))])
