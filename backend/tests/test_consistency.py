import math,random
import networkx as nx
from backend.app.core.astar import astar
from backend.app.core.dijkstra import dijkstra
from backend.app.core.graph import Scenario

def test_real_reference_consistency(real):
    # Seeded, mixed reachable/unreachable origins and destinations. Small
    # regression sample; the full stratified 100-pair-per-mode experiment is separate.
    rng=random.Random(20261230)
    for g in real.graphs.values():
        blocked=frozenset(rng.sample(sorted(g.edges_by_id),3))
        for scenario in [Scenario(),Scenario(blocked)]:
            ref=nx.MultiDiGraph();ref.add_nodes_from(g.nodes)
            for e in g.edges_by_id.values():
                if g.available(e,scenario):ref.add_edge(e.u,e.v,key=e.edge_id,time=g.weight(e,'time',scenario),distance=e.length_m)
            for _ in range(8):
                u,v=rng.sample(sorted(g.nodes),2)
                for metric in ('time','distance'):
                    a=astar(g,u,v,metric,scenario);d=dijkstra(g,u,v,metric,scenario)
                    try:actual=nx.shortest_path_length(ref,u,v,weight=metric)
                    except nx.NetworkXNoPath:actual=None
                    assert a.reachable==d.reachable==(actual is not None)
                    if a.reachable:
                        assert math.isclose(a.cost,d.cost,rel_tol=1e-9,abs_tol=1e-6)
                        assert math.isclose(a.cost,actual,rel_tol=1e-9,abs_tol=1e-6)
                        assert not any(i in blocked for i in a.edge_ids) if scenario.blocked else True
