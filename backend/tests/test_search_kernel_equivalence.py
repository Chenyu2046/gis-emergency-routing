"""Exact, independently frozen kernel regression (synthetic unit fixtures).
The pre-P13 baseline is retained for A/B reproduction. Test exact predecessor
and settlement order, not just cost, including reverse and finite cutoffs.
"""
import math
import pytest
from backend.app.core.search import search,path
from backend.tests.test_differential import fixture
from experiments.search_kernel_ab import load_variant
OLD=load_variant('baseline')

@pytest.mark.parametrize('seed',[0,3,7])
def test_exact_search_semantics(seed):
    g,scene=fixture(seed)
    for impedance in ('time','distance'):
        for source in g.nodes:
            for reverse in (False,True):
                for cutoff in (0.,20.,100.,math.inf):
                    a=OLD.search(g,source,impedance=impedance,scenario=scene,reverse=reverse,cutoff=cutoff)
                    b=search(g,source,impedance=impedance,scenario=scene,reverse=reverse,cutoff=cutoff)
                    assert list(a.distances.items())==list(b.distances.items())
                    assert list(a.previous.items())==list(b.previous.items())
                    assert a.expanded==b.expanded
            for target in g.nodes:
                for alg in (False,True):
                    a=OLD.path(g,source,target,impedance,scene,use_astar=alg)
                    b=path(g,source,target,impedance,scene,use_astar=alg)
                    assert (a.reachable,a.cost,a.network_distance_m,a.network_time_s,a.nodes,a.edge_ids,a.coords,a.expanded_nodes)==(b.reachable,b.cost,b.network_distance_m,b.network_time_s,b.nodes,b.edge_ids,b.coords,b.expanded_nodes)
                    # Also exercise A* finite cutoff, including unreachable.
                    a=OLD.search(g,source,target,impedance,scene,cutoff=100.,use_astar=alg)
                    b=search(g,source,target,impedance,scene,cutoff=100.,use_astar=alg)
                    assert list(a.distances.items())==list(b.distances.items()) and list(a.previous.items())==list(b.previous.items()) and a.expanded==b.expanded

def test_search_parameter_error_equivalence():
    g,scene=fixture(0);u=next(iter(g.nodes))
    for args,kwargs in [((-1,),{}),((u,-1),{}),((u,),{'cutoff':-1}),((u,),{'impedance':'bad'}),((u,),{'use_astar':True}),((u,u),{'reverse':True,'use_astar':True})]:
        with pytest.raises(ValueError) as baseline:OLD.search(g,*args,scenario=scene,**kwargs)
        with pytest.raises(ValueError) as current:search(g,*args,scenario=scene,**kwargs)
        assert str(baseline.value)==str(current.value)
