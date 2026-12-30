"""Targeted, explicitly simulated facility-access stress scenario (no actual accident claim)."""
import json,csv,argparse,math
from pathlib import Path
from backend.app.dataset import Dataset
from backend.app.core.mclp import coverage_map,greedy,summarize
from backend.app.core.astar import astar
from experiments.benchmark_efficiency import scen,write_json

def run(ds,demo,out):
    walk=ds.graphs['walk'];drive=ds.graphs['drive'];threshold=600.
    B=list(dict.fromkeys(x['blocked_segment_id'] for x in demo.values()))
    cov0,t0=coverage_map(walk,ds.demands,ds.candidates,threshold)
    base=greedy(ds.demands,cov0,t0,3)
    # A targeted stress test: after the two route closures, additionally close
    # all available entrance-neighbour segments of the first selected facility
    # whose node has <=3 such segments. This explicitly studies an isolated
    # snapped access node, not a verified real facility closure.
    C=B.copy();stress=None
    for fid in base['selected']:
        fac=next(x for x in ds.candidates if x.id==fid)
        adjacent=sorted({e.segment_id for e in walk.adj.get(fac.node,())+walk.rev_adj.get(fac.node,())}-set(C))
        if 1<=len(adjacent)<=5-len(C):
            C.extend(adjacent);stress={'simulated_access_fac_id':fid,'added_segment_count':len(adjacent),'selection_rule':'first baseline-selected facility with at most three remaining adjacent segments; all mapped snapped-node access edges closed'};break
    if stress is None:
        # Keep scenario size bounded and record exactly why the fallback was used.
        fac=next(x for x in ds.candidates if x.id==base['selected'][0]);adjacent=sorted({e.segment_id for e in walk.adj.get(fac.node,())+walk.rev_adj.get(fac.node,())}-set(C))
        C.extend(adjacent[:max(0,5-len(C))]);stress={'simulated_access_fac_id':fac.id,'added_segment_count':len(C)-len(B),'selection_rule':'baseline-selected first facility access subset (not complete isolation)'}
    u,v=demo['drive']['source_node'],demo['drive']['target_node']
    results=[]
    for name,ids in [('A_baseline',[]),('B_closure',B),('C_access_stress',C)]:
        r=astar(drive,u,v,'time',scen(ds,ids,'drive'))
        cov,times=coverage_map(walk,ds.demands,ds.candidates,threshold,scen(ds,ids,'walk'))
        fixed=summarize(ds.demands,cov,times,base['selected']);res=greedy(ds.demands,cov,times,3)
        assert fixed['covered_population']<=base['covered_population']+1e-6
        results.append({'scenario':name,'segment_ids':ids,'drive_reachable':r.reachable,'drive_network_time_s':r.network_time_s,'drive_network_distance_m':r.network_distance_m,
                        'population_total':base['total_population'],'fixed_facilities':base['selected'],'fixed_covered_population':fixed['covered_population'],'fixed_coverage_pct':fixed['coverage_rate_pct'],
                        'reselected_facilities':res['selected'],'reselected_covered_population':res['covered_population'],'reselected_coverage_pct':res['coverage_rate_pct'],'coverage_drop_pp':base['coverage_rate_pct']-fixed['coverage_rate_pct']})
    write_json(out/'scenario_results.json',results);write_json(out/'scenario_parameters.json',{'simulation_only':True,'threshold_sec':threshold,'k':3,'method_C':stress})
    with (out/'scenario_results.csv').open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(results[0]));w.writeheader();w.writerows(results)
    for x in results:print(x['scenario'],'time',x['drive_network_time_s'],'fixed',x['fixed_coverage_pct'],'reselected',x['reselected_coverage_pct'])
    return results
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--out',type=Path,default=Path('experiments/outputs'));a=p.parse_args()
    ds=Dataset(a.database);demo=json.loads((a.database.parent/'demo.json').read_text(encoding='utf-8'));run(ds,demo,a.out)
