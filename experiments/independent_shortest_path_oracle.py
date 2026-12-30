"""Read original real benchmark and verify all paired costs with independent SciPy.

Build a sparse forward directed graph from SQLite fields (parallel arc minimum),
not production adjacency/search. Replay each unique benchmark OD with production
Dijkstra and A*, independently checking geometry/positive route and A* lower bound.
Add a clearly simulated actual-edge partial closure/slowdown scenario.
"""
from __future__ import annotations
from contextlib import closing
import argparse,collections,csv,hashlib,json,math,sqlite3,time
from pathlib import Path
import numpy as np
import geopandas as gpd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra as sp_dijkstra
from backend.app.dataset import Dataset
from backend.app.core.graph import Scenario
from backend.app.core.dijkstra import dijkstra
from backend.app.core.astar import astar

def raw(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:
        nodes={int(n):(float(x),float(y)) for n,x,y in c.execute('select node_id,x,y from nodes')}
        rows=collections.defaultdict(list)
        for eid,sid,u,v,mode,dist,secs,blocked in c.execute('select edge_id,segment_id,u,v,network_mode,weight_dist_m,weight_time_base_s,default_blocked from edges'):
            rows[mode].append((int(eid),int(sid),int(u),int(v),float(dist),float(secs),bool(blocked)))
    geo=gpd.read_file(path,layer='edges',columns=['edge_id']);assert geo.crs.to_epsg()==32648
    geometry={int(r.edge_id):tuple(tuple(map(float,p)) for p in r.geometry.coords) for r in geo.itertuples()}
    return nodes,dict(rows),geometry

def sparse(rows,nodes,kind,blocked,factors):
    ns=sorted({n for e in rows for n in e[2:4]});ix={n:i for i,n in enumerate(ns)};xy=np.array([nodes[n] for n in ns])
    arcs={};active=[]
    vmax=max(e[4]/e[5] for e in rows if not e[-1])
    for eid,sid,u,v,d,t,default in rows:
        if default or eid in blocked:continue
        w=d if kind=='distance' else t/factors.get(eid,1.);assert w>0 and math.isfinite(w)
        i,j=ix[u],ix[v];arcs[i,j]=min(arcs.get((i,j),math.inf),w);active.append((i,j,w))
    row,col=zip(*arcs);m=csr_matrix((list(arcs.values()),(row,col)),shape=(len(ns),len(ns)),dtype=float)
    return m,ix,xy,vmax,np.array(active,dtype=float)

def check_path(z,u,v,nodes,rows,geo,blocked,factors,kind,oracle):
    if not math.isfinite(oracle):
        assert not z.reachable and z.cost is None and not z.edge_ids and not z.nodes and not z.coords
        return 0,0.
    assert z.reachable and len(z.nodes)==len(z.edge_ids)+1 and z.nodes[0]==u and z.nodes[-1]==v and len(set(z.nodes))==len(z.nodes)
    assert math.isclose(float(z.cost),oracle,abs_tol=1e-6,rel_tol=1e-9)
    dist=[];secs=[];coords=[nodes[u]]
    for e,a,b in zip(z.edge_ids,z.nodes,z.nodes[1:]):
        assert e not in blocked and e in rows
        _,sid,x,y,d,t,blocked_default=rows[e]
        assert (a,b)==(x,y) and not blocked_default
        g=geo[e];assert math.dist(g[0],nodes[a])<1e-7 and math.dist(g[-1],nodes[b])<1e-7
        coords.extend(g[1:]);dist.append(d);secs.append(t/factors.get(e,1.))
    d,t=math.fsum(dist),math.fsum(secs)
    assert math.isclose(d,z.network_distance_m,abs_tol=1e-6) and math.isclose(t,z.network_time_s,abs_tol=1e-6)
    assert math.isclose(oracle,d if kind=='distance' else t,abs_tol=1e-6)
    assert len(coords)==len(z.coords) and all(math.dist(a,b)<1e-8 for a,b in zip(coords,z.coords))
    return len(z.edge_ids),abs(float(z.cost)-oracle)

def group(ds,nodes,rows,geometry,mode,kind,scenario_name,blocked,factors,pairs,logs):
    start=time.perf_counter();m,ix,xy,vmax,active=sparse(rows,nodes,kind,blocked,factors)
    src=sorted({u for u,v in pairs});si={n:i for i,n in enumerate(src)}
    result=sp_dijkstra(m,directed=True,indices=[ix[n] for n in src],return_predecessors=False)
    wanted={(u,v):float(result[si[u],ix[v]]) for u,v in pairs}
    hist_checked=0;hist_cost_error=0.;hist_reachable=0
    for row in logs:
        od=(int(row['u']),int(row['v']));w=wanted[od];expect=row['reachable']=='True'
        assert math.isfinite(w)==expect and row['consistent']=='True'
        if expect:
            diff=max(abs(float(row['d_cost'])-w),abs(float(row['a_cost'])-w));hist_cost_error=max(hist_cost_error,diff)
            assert diff<1e-6;hist_reachable+=1
        else:assert row['d_cost']==row['a_cost']==''
        hist_checked+=1
    dictionary={r[0]:r for r in rows};sc=Scenario(frozenset(blocked),factors)
    arcs_i=active[:,0].astype(np.int64);arcs_j=active[:,1].astype(np.int64);arcs_w=active[:,2]
    max_residual=0.;heuristic_checks=0
    # Direct consistency check: all active directed arcs for each actual
    # destination, using original base-mode maximal effective speed.
    for target in sorted({v for u,v in pairs}):
        h=np.hypot(xy[:,0]-xy[ix[target],0],xy[:,1]-xy[ix[target],1]);h=h if kind=='distance' else h/vmax
        assert h[ix[target]]==0;v=float(np.max(h[arcs_i]-arcs_w-h[arcs_j]));max_residual=max(max_residual,v);assert v<1e-6
        heuristic_checks+=len(arcs_i)
    replay_error=0.;replay_reachable=0;traversed=0;h_pair_over=0.
    for u,v in pairs:
        w=wanted[u,v]
        a=dijkstra(ds.graphs[mode],u,v,kind,sc);b=astar(ds.graphs[mode],u,v,kind,sc)
        for z in (a,b):
            n,d=check_path(z,u,v,nodes,dictionary,geometry,blocked,factors,kind,w);traversed+=n;replay_error=max(replay_error,d)
        if math.isfinite(w):
            replay_reachable+=1
            h=math.dist(nodes[u],nodes[v]);h=h if kind=='distance' else h/vmax
            h_pair_over=max(h_pair_over,h-w);assert h<=w+1e-6
    out={'mode':mode,'impedance':kind,'scenario':scenario_name,'actual_unique_od_replayed':len(pairs),'history_benchmark_rows_checked':hist_checked,'history_reachable_rows':hist_reachable,'history_cost_max_abs_error':hist_cost_error,'replay_two_algorithm_searches':2*len(pairs),'replay_reachable_od':replay_reachable,'replay_cost_max_abs_error':replay_error,'actual_path_edges_and_geometry_verified':traversed,'actual_arc_target_heuristic_consistency_checks':heuristic_checks,'max_positive_heuristic_consistency_residual':max_residual,'max_pair_lower_bound_overestimate':h_pair_over,'blocked_directed_edges':len(blocked),'reduced_speed_directed_edges':len(factors),'all_reachability_cost_geometry_and_direction_checks_pass':True,'elapsed_s':time.perf_counter()-start}
    print(mode,kind,scenario_name,'PASS',len(pairs),'history rows',hist_checked,'oracle errors',hist_cost_error,replay_error,flush=True)
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--benchmark',type=Path,default=Path('experiments/outputs/benchmark.csv'));p.add_argument('--out',type=Path,default=Path('experiments/published/independent_shortest_path_oracle.json'));p.add_argument('--private',type=Path,default=Path('docs/private/independent_shortest_path_scenarios.json'));a=p.parse_args()
    nodes,rows,geometry=raw(a.database);ds=Dataset(a.database)
    with a.benchmark.open(newline='') as f:history=list(csv.DictReader(f))
    assert len(history)==2400
    B={v['blocked_segment_id'] for v in ds.demo.values()};summaries=[];private={}
    for mode in ('drive','walk'):
        d=ds.demo[mode];original=astar(ds.graphs[mode],d['source_node'],d['target_node']);assert len(original.edge_ids)>5
        edges=list(original.edge_ids);mid=len(edges)//2;E={edges[mid]};ef={edges[mid-1]:.45,edges[mid+1]:.75}
        private[mode]={'simulated_one_direction_closure':sorted(E),'simulated_speed_factors':ef}
        for kind in ('time','distance'):
            for name,blocked,factors in [('A_baseline',set(),{}),('B_closure',{r[0] for r in rows[mode] if r[1] in B},{}),('E_directed_and_damage',E,ef)]:
                h=[r for r in history if r['mode']==mode and r['impedance']==kind and r['scenario']==name]
                if h:pairs=sorted({(int(r['u']),int(r['v'])) for r in h})
                else:
                    original_pairs=sorted({(int(r['u']),int(r['v'])) for r in history if r['mode']==mode and r['impedance']==kind and r['scenario']=='A_baseline'})
                    pairs=sorted(set(original_pairs[::5]+[(d['source_node'],d['target_node'])]))
                q=group(ds,nodes,rows[mode],geometry,mode,kind,name,blocked,factors,pairs,h);summaries.append(q)
    assert sum(s['history_benchmark_rows_checked'] for s in summaries)==2400
    stats={'status':'PASS','base_database_sha256':hashlib.sha256(a.database.read_bytes()).hexdigest(),'original_benchmark_sha256':hashlib.sha256(a.benchmark.read_bytes()).hexdigest(),'all_original_history_pair_comparisons_verified':2400,'original_two_algorithm_cost_records_verified':4800,'actual_unique_scenario_mode_impedance_od_replayed':sum(x['actual_unique_od_replayed'] for x in summaries),'actual_two_algorithm_searches_replayed':sum(x['replay_two_algorithm_searches'] for x in summaries),'actual_path_edges_and_geometry_verified':sum(x['actual_path_edges_and_geometry_verified'] for x in summaries),'actual_arc_target_heuristic_consistency_checks':sum(x['actual_arc_target_heuristic_consistency_checks'] for x in summaries),'groups':summaries,'claim_boundary':'Independent sparse solver for same static directed network and historical simulation. E is actual real edges with simulated partial direction closure and speed factors, not actual road regulation/disaster. No production speed or true route safety claim.'}
    a.out.write_text(json.dumps(stats,indent=2)+'\n', encoding='utf-8');a.private.write_text(json.dumps(private,indent=2)+'\n', encoding='utf-8');print('PASS',stats['actual_two_algorithm_searches_replayed'],stats['actual_arc_target_heuristic_consistency_checks'],flush=True)
if __name__=='__main__':main()
