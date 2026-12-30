"""Real-data sensitivity and independent exhaustive MCLP checks (k<=3).

Exact enumeration is only an experimental comparator; production uses greedy.
Public summary omits all geographic identifiers. No actual disaster claim.
"""
from __future__ import annotations
import argparse,hashlib,itertools,json,math,time
from pathlib import Path
from backend.app.dataset import Dataset
from backend.app.core.graph import Scenario
from backend.app.core.astar import astar
from backend.app.core.dijkstra import dijkstra
from backend.app.core.mclp import coverage_map,greedy


def exact_small(demands,cov,k):
    if not 1 <= k <= min(3,len(cov)):
        raise ValueError('exact comparator limited to k=1..3')
    weights={d.id:d.population for d in demands}
    start=time.perf_counter();ids=sorted(cov);best=None;best_score=-1.;evaluated=0
    for choice in itertools.combinations(ids,k):
        # independent exhaustive union calculation: no implementation greedy calls
        unique=set().union(*(cov[f] for f in choice))
        score=math.fsum(weights[d] for d in unique)
        if score>best_score+1e-9:best,best_score=choice,score
        evaluated+=1
    return best,best_score,evaluated,(time.perf_counter()-start)*1000


def run(ds):
    total=math.fsum(d.population for d in ds.demands)
    graph=ds.graphs['walk'];cov_previous=None;grid=[];exact_rows=[]
    for minutes in (5,10,15,20):
        c,t=coverage_map(graph,ds.demands,ds.candidates,60*minutes)
        if cov_previous is not None:
            assert all(cov_previous[i]<=c[i] for i in c),'increasing threshold removed reachable demands'
        cov_previous=c
        prev=-1.
        for k in range(1,7):
            r=greedy(ds.demands,c,t,k);v=r['covered_population']
            assert prev<=v+1e-8 and v<=total+1e-8
            assert math.isclose(r['total_population'],total,abs_tol=1e-8)
            prev=v
            grid.append({'threshold_min':minutes,'k':k,'coverage_rate_pct':r['coverage_rate_pct'],'covered_population':v})
            if k<=3 and minutes in (5,10,15):
                best,bv,n,ms=exact_small(ds.demands,c,k)
                assert bv+1e-6>=v
                assert n==math.comb(len(c),k)
                assert (k!=1 or math.isclose(bv,v,abs_tol=1e-6))
                exact_rows.append({'threshold_min':minutes,'k':k,'combinations':n,'greedy_population':v,'exact_population':bv,
                                   'greedy_coverage_pct':100*v/total,'exact_coverage_pct':100*bv/total,'gap_pp':100*(bv-v)/total,
                                   'ratio_pct':100*v/bv if bv else None,'exact_elapsed_ms':ms})
        print(f'coverage threshold {minutes} min: complete',flush=True)
    factors=[];d=ds.demo['drive'];g=ds.graphs['drive'];ids=g.segment_to_edges[d['blocked_segment_id']];previous=-1
    for factor in (1,.75,.50,.25,.10,0):
        sc=Scenario(frozenset(ids)) if factor==0 else Scenario(factors={i:factor for i in ids})
        a=astar(g,d['source_node'],d['target_node'],'time',sc);b=dijkstra(g,d['source_node'],d['target_node'],'time',sc)
        assert a.reachable==b.reachable and (not a.reachable or math.isclose(a.cost,b.cost,rel_tol=1e-9,abs_tol=1e-6))
        if a.reachable:
            assert a.cost>=previous-1e-8;previous=a.cost
        factors.append({'factor':factor,'closed':factor==0,'reachable':a.reachable,'time_s':a.network_time_s,'distance_m':a.network_distance_m,'both_algorithms_consistent':True})
    return {'model':'teaching simulation; real OSM/WorldPop geographic identifiers removed','population_denominator':total,
            'candidate_count':len(ds.candidates),'coverage_grid':grid,'exhaustive_checks':exact_rows,'damage_sweep':factors}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--out',type=Path,default=Path('experiments/published/sensitivity.json'));a=p.parse_args()
    r=run(Dataset(a.database));r['database_sha256']=hashlib.sha256(a.database.read_bytes()).hexdigest();r['generated_utc']=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print('PASS:',len(r['coverage_grid']), 'k×threshold cells,',sum(x['combinations'] for x in r['exhaustive_checks']), 'exact combinations,',len(r['damage_sweep']),'road states',flush=True)
